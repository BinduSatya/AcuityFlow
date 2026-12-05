from collections import deque
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from . import relational_identity as identity
from .config import Settings
from .identity_mail import deliver_credential
from .relational_identity import NativeActor

SESSION_COOKIE = "af_native_session"
CSRF_COOKIE = "af_native_csrf"
API_PREFIX = "/api/v2"
ROLE_CODE = r"^[A-Z][A-Z0-9_]*$"
PERMISSION_CODE = r"^[a-z][a-z0-9_.]*$"
RoleCode = Annotated[str, StringConstraints(pattern=ROLE_CODE, max_length=64)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    email: str = Field(min_length=1, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=256)


class Invitation(Input):
    email: str = Field(min_length=1, max_length=254)
    employee_no: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=160)
    role_code: RoleCode = "EMPLOYEE"
    reason: Reason


class OneTimeCredential(Input):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    password: SecretStr = Field(min_length=12, max_length=256)


class RoleChange(Input):
    reason: Reason


class AccountStatus(Input):
    status: Literal["active", "inactive"]
    version: int = Field(ge=1)
    reason: Reason


class RoleCreate(Input):
    code: RoleCode
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    reason: Reason


class PermissionChange(Input):
    permission_codes: list[
        Annotated[str, StringConstraints(pattern=PERMISSION_CODE, max_length=64)]
    ]
    active: bool
    version: int = Field(ge=1)
    reason: Reason


class NativeLoginLimit:
    """Bound password verification work per source address."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.attempts: dict[str, deque[float]] = {}

    def check(self, request: Request) -> None:
        host = request.client.host if request.client else "local"
        current = monotonic()
        with self.lock:
            if len(self.attempts) >= 4096:
                self.attempts = {
                    key: times for key, times in self.attempts.items() if times[-1] > current - 60
                }
            if host not in self.attempts and len(self.attempts) >= 4096:
                raise HTTPException(429, "Too many login attempts. Try again shortly.")
            attempts = self.attempts.setdefault(host, deque())
            while attempts and attempts[0] <= current - 60:
                attempts.popleft()
            if len(attempts) >= 30:
                raise HTTPException(429, "Too many login attempts. Try again shortly.")
            attempts.append(current)


def native_pool(request: Request) -> ConnectionPool:
    pool = getattr(request.app.state.store, "pool", None)
    if pool is None:
        raise HTTPException(503, "Relational API requires PostgreSQL")
    return pool


def native_credentials(request: Request) -> tuple[str, str]:
    session = request.cookies.get(SESSION_COOKIE)
    if not session:
        raise HTTPException(401, "Authentication required")
    csrf = request.headers.get("x-csrf-token")
    if not csrf:
        raise HTTPException(403, "CSRF rejected")
    return session, csrf


def native_actor(request: Request, pool: ConnectionPool = Depends(native_pool)) -> NativeActor:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        session, csrf = request.cookies.get(SESSION_COOKIE), None
    else:
        session, csrf = native_credentials(request)
    with pool.connection() as conn:
        return identity.require_actor(conn, session, csrf_token=csrf)


def native_identity_router(settings: Settings) -> APIRouter:
    router = APIRouter(prefix=API_PREFIX, tags=["Relational identity"])
    login_limit = NativeLoginLimit()

    @router.post("/auth/login")
    def login(
        payload: Login,
        request: Request,
        response: Response,
        pool: ConnectionPool = Depends(native_pool),
    ):
        login_limit.check(request)
        session, csrf, actor = identity.login(
            pool, payload.email, payload.password.get_secret_value(), settings.session_ttl_minutes
        )
        from .canonical_github_sync import queue_sync

        with pool.connection() as conn:
            queue_sync(conn, actor.user_id)
        response.headers["Cache-Control"] = "no-store"
        response.set_cookie(
            SESSION_COOKIE,
            session,
            path=API_PREFIX,
            httponly=True,
            samesite="lax",
            secure=settings.cookie_secure,
            max_age=settings.session_ttl_minutes * 60,
        )
        response.set_cookie(
            CSRF_COOKIE,
            csrf,
            httponly=False,
            samesite="lax",
            secure=settings.cookie_secure,
            max_age=settings.session_ttl_minutes * 60,
        )
        return actor.public()

    @router.get("/me")
    @router.get("/auth/me")
    def me(response: Response, actor: NativeActor = Depends(native_actor)):
        response.headers["Cache-Control"] = "no-store"
        return actor.public()

    @router.post("/auth/logout", status_code=204)
    def logout(request: Request, response: Response, pool: ConnectionPool = Depends(native_pool)):
        identity.logout(pool, *native_credentials(request))
        response.delete_cookie(
            SESSION_COOKIE, path=API_PREFIX, httponly=True, secure=settings.cookie_secure
        )
        response.delete_cookie(CSRF_COOKIE, secure=settings.cookie_secure)

    @router.post("/invitations", status_code=201)
    def invite(
        payload: Invitation,
        request: Request,
        response: Response,
        pool: ConnectionPool = Depends(native_pool),
    ):
        employee_no, display_name = payload.employee_no.strip(), payload.display_name.strip()
        if not employee_no or not display_name:
            raise HTTPException(422, "Employee number and display name are required")
        response.headers["Cache-Control"] = "no-store"
        issued = identity.issue_invitation(
            pool,
            *native_credentials(request),
            email=payload.email,
            employee_no=employee_no,
            display_name=display_name,
            role_code=payload.role_code,
            reason=payload.reason,
        )
        issued["delivery"] = deliver_credential(
            settings,
            recipient=identity.normalized_email(payload.email),
            token=issued["invitationToken"],
            kind="invite",
        )
        return issued

    @router.post("/invitations/accept")
    def accept(payload: OneTimeCredential, pool: ConnectionPool = Depends(native_pool)):
        return identity.consume_credential(
            pool, payload.token, payload.password.get_secret_value(), "invite"
        )

    @router.post("/users/{user_id}/reset-token", status_code=201)
    def reset_token(
        user_id: UUID,
        payload: RoleChange,
        request: Request,
        response: Response,
        pool: ConnectionPool = Depends(native_pool),
    ):
        response.headers["Cache-Control"] = "no-store"
        issued, recipient = identity.issue_password_reset(
            pool, *native_credentials(request), user_id, payload.reason
        )
        issued["delivery"] = deliver_credential(
            settings, recipient=recipient, token=issued["resetToken"], kind="reset"
        )
        return issued

    @router.post("/auth/password-reset")
    def reset(payload: OneTimeCredential, pool: ConnectionPool = Depends(native_pool)):
        return identity.consume_credential(
            pool, payload.token, payload.password.get_secret_value(), "reset"
        )

    @router.get("/users")
    def users(
        actor: NativeActor = Depends(native_actor),
        pool: ConnectionPool = Depends(native_pool),
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        return identity.list_accounts(pool, actor, limit, offset)

    @router.patch("/users/{user_id}/status")
    def update_status(
        user_id: UUID,
        payload: AccountStatus,
        request: Request,
        pool: ConnectionPool = Depends(native_pool),
    ):
        return identity.change_account_status(
            pool,
            *native_credentials(request),
            user_id,
            payload.status,
            payload.version,
            payload.reason,
        )

    @router.get("/roles")
    def roles(
        actor: NativeActor = Depends(native_actor), pool: ConnectionPool = Depends(native_pool)
    ):
        return identity.list_roles(pool, actor)

    @router.post("/roles", status_code=201)
    def create_role(
        payload: RoleCreate, request: Request, pool: ConnectionPool = Depends(native_pool)
    ):
        return identity.create_role(
            pool, *native_credentials(request), payload.code, payload.name, payload.reason
        )

    @router.put("/roles/{role_code}/permissions")
    def permissions(
        role_code: RoleCode,
        payload: PermissionChange,
        request: Request,
        pool: ConnectionPool = Depends(native_pool),
    ):
        return identity.change_role_permissions(
            pool,
            *native_credentials(request),
            role_code,
            payload.permission_codes,
            payload.active,
            payload.version,
            payload.reason,
        )

    @router.put("/users/{user_id}/roles/{role_code}")
    def grant(
        user_id: UUID,
        role_code: RoleCode,
        payload: RoleChange,
        request: Request,
        pool: ConnectionPool = Depends(native_pool),
    ):
        role_assignment = identity.change_assignment(
            pool,
            *native_credentials(request),
            user_id=user_id,
            role_code=role_code,
            reason=payload.reason,
            revoke=False,
        )
        return {"assignmentId": role_assignment}

    @router.post("/users/{user_id}/roles/{role_code}/revoke")
    def revoke(
        user_id: UUID,
        role_code: RoleCode,
        payload: RoleChange,
        request: Request,
        pool: ConnectionPool = Depends(native_pool),
    ):
        role_assignment = identity.change_assignment(
            pool,
            *native_credentials(request),
            user_id=user_id,
            role_code=role_code,
            reason=payload.reason,
            revoke=True,
        )
        return {"assignmentId": role_assignment}

    return router
