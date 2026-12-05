"""Per-user GitHub authorization and direct repository actions for the native API."""

import hmac
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import UUID

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from psycopg import errors
from psycopg_pool import ConnectionPool
from pydantic import Field

from . import canonical_github_reads as cached_github
from .config import Settings
from .github_auth_service import FLOW_COOKIE, FLOW_SECONDS, begin_flow, exchange_user, read_flow
from .github_user_service import (
    accessible_repositories,
    app_install_url,
    authorized_repo,
    github_request,
    has_installation,
    repository_action,
)
from .relational_identity import NativeActor, login_user_id, require_actor
from .relational_identity_routes import (
    API_PREFIX,
    CSRF_COOKIE,
    SESSION_COOKIE,
    Input,
    native_actor,
    native_pool,
)
from .security import token_digest

POOL_DEP = Depends(native_pool)
ACTOR_DEP = Depends(native_actor)
PAGE_DEP = Query(1, ge=1, le=1000)


class IssueCreate(Input):
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(default="", max_length=10000)
    assignees: list[str] = Field(default_factory=list, max_length=20)


class IssueUpdate(Input):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = Field(default=None, max_length=10000)
    state: str | None = Field(default=None, pattern="^(open|closed)$")
    assignees: list[str] | None = Field(default=None, max_length=20)


class PullCreate(Input):
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(default="", max_length=10000)
    head: str = Field(min_length=1, max_length=250)
    base: str = Field(min_length=1, max_length=250)
    draft: bool = False


class PullUpdate(Input):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = Field(default=None, max_length=10000)
    state: str | None = Field(default=None, pattern="^(open|closed)$")


class Comment(Input):
    body: str = Field(min_length=1, max_length=10000)


class Review(Input):
    event: str = Field(pattern="^(APPROVE|REQUEST_CHANGES|COMMENT)$")
    body: str = Field(default="", max_length=10000)


class Reviewers(Input):
    reviewers: list[str] = Field(min_length=1, max_length=15)


def _cipher(settings: Settings) -> Fernet:
    try:
        return Fernet(settings.github_token_encryption_key.encode())
    except (ValueError, TypeError) as exc:
        raise HTTPException(503, "GitHub credential encryption is not configured") from exc


def _require_oauth_configuration(settings: Settings) -> None:
    _cipher(settings)
    if not settings.github_callback_url.endswith("/api/v2/auth/github/callback"):
        raise HTTPException(503, "Set GITHUB_CALLBACK_URL to the native /api/v2 callback")
    if not settings.github_client_id or not settings.github_client_secret:
        raise HTTPException(503, "Set GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET for GitHub sign-in")


def _save(pool: ConnectionPool, user_id: UUID, credentials: dict, settings: Settings) -> None:
    if not all(
        credentials.get(key)
        for key in ("access_token", "refresh_token", "expires_in", "refresh_token_expires_in")
    ):
        raise HTTPException(502, "GitHub did not return renewable user authorization")
    try:
        github_id = int(credentials["id"])
        cipher = _cipher(settings)
        now = datetime.now(UTC)
        access_expiry = now + timedelta(seconds=int(credentials["expires_in"]))
        refresh_expiry = now + timedelta(seconds=int(credentials["refresh_token_expires_in"]))
    except (ValueError, TypeError) as exc:
        raise HTTPException(502, "Invalid GitHub authorization") from exc
    try:
        with pool.connection() as conn:
            conflict = conn.execute(
                "SELECT user_id FROM integration.github_users WHERE github_id=%s", (github_id,)
            ).fetchone()
            if conflict and conflict[0] != user_id:
                raise HTTPException(409, "GitHub account is already linked to another user")
            previous = conn.execute(
                "SELECT github_id FROM integration.github_users WHERE user_id=%s FOR UPDATE",
                (user_id,),
            ).fetchone()
            if previous and previous[0] != github_id:
                raise HTTPException(409, "Disconnect the existing GitHub account first")
            conn.execute(
                """
            INSERT INTO integration.github_users
                (user_id,github_id,login,access_token,refresh_token,access_expires_at,refresh_expires_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (user_id) DO UPDATE SET login=excluded.login,
                access_token=excluded.access_token,refresh_token=excluded.refresh_token,
                access_expires_at=excluded.access_expires_at,
                refresh_expires_at=excluded.refresh_expires_at,updated_at=now()
        """,
                (
                    user_id,
                    github_id,
                    credentials["login"],
                    cipher.encrypt(credentials["access_token"].encode()),
                    cipher.encrypt(credentials["refresh_token"].encode()),
                    access_expiry,
                    refresh_expiry,
                ),
            )
    except errors.UniqueViolation as exc:
        raise HTTPException(409, "GitHub account is already linked to another user") from exc


def _token(pool: ConnectionPool, user_id: UUID, settings: Settings) -> str:
    cipher = _cipher(settings)
    with pool.connection() as conn:
        record = conn.execute(
            """
            SELECT access_token,refresh_token,access_expires_at,refresh_expires_at
            FROM integration.github_users WHERE user_id=%s FOR UPDATE
        """,
            (user_id,),
        ).fetchone()
        if not record or not record[0]:
            raise HTTPException(403, "Connect your GitHub account first")
        access, refresh, expires, refresh_expires = record
        try:
            if expires and expires > datetime.now(UTC) + timedelta(minutes=2):
                return cipher.decrypt(access).decode()
            if not refresh or (refresh_expires and refresh_expires <= datetime.now(UTC)):
                raise HTTPException(403, "GitHub authorization expired; reconnect")
            response = httpx.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": settings.github_client_id,
                    "client_secret": settings.github_client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": cipher.decrypt(refresh).decode(),
                },
                timeout=15,
            )
            if response.status_code in {400, 401, 403}:
                raise HTTPException(403, "GitHub authorization expired; reconnect")
            response.raise_for_status()
            renewed = response.json()
            if not all(
                renewed.get(key)
                for key in (
                    "access_token",
                    "refresh_token",
                    "expires_in",
                    "refresh_token_expires_in",
                )
            ):
                raise HTTPException(403, "GitHub authorization expired; reconnect")
            now = datetime.now(UTC)
            conn.execute(
                """
                UPDATE integration.github_users SET access_token=%s,refresh_token=%s,
                    access_expires_at=%s,refresh_expires_at=%s,updated_at=now()
                WHERE user_id=%s
            """,
                (
                    cipher.encrypt(renewed["access_token"].encode()),
                    cipher.encrypt(renewed["refresh_token"].encode()),
                    now + timedelta(seconds=int(renewed["expires_in"])),
                    now + timedelta(seconds=int(renewed["refresh_token_expires_in"])),
                    user_id,
                ),
            )
            return renewed["access_token"]
        except InvalidToken as exc:
            raise HTTPException(503, "GitHub credentials cannot be decrypted") from exc
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise HTTPException(502, "Could not refresh GitHub authorization") from exc


def native_github_user_router(settings: Settings) -> APIRouter:
    router = APIRouter(prefix=API_PREFIX, tags=["Native GitHub user"])

    @router.get("/auth/github/start")
    def start(request: Request, intent: str = "link", pool: ConnectionPool = POOL_DEP):
        _require_oauth_configuration(settings)
        session = request.cookies.get(SESSION_COOKIE)
        if intent == "link":
            with pool.connection() as conn:
                require_actor(conn, session)
        url, flow = begin_flow(
            settings.github_client_id,
            settings.github_client_secret,
            settings.github_callback_url,
            intent,
            session,
        )
        result = RedirectResponse(url)
        result.set_cookie(
            FLOW_COOKIE,
            flow,
            path="/api/v2/auth/github",
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
            max_age=FLOW_SECONDS,
        )
        return result

    @router.get("/auth/github/callback")
    def callback(
        request: Request,
        code: str | None = None,
        state: str | None = None,
        error: str | None = None,
        pool: ConnectionPool = POOL_DEP,
    ):
        session_data = None
        try:
            flow = read_flow(request.cookies.get(FLOW_COOKIE), state, settings.github_client_secret)
            if error or not code:
                raise HTTPException(400, "GitHub authorization was cancelled")
            credentials = exchange_user(
                code,
                flow["verifier"],
                settings.github_client_id,
                settings.github_client_secret,
                settings.github_callback_url,
            )
            if flow["intent"] == "link":
                session = request.cookies.get(SESSION_COOKIE)
                if not session or not hmac.compare_digest(
                    token_digest(session), flow["session_digest"] or ""
                ):
                    raise HTTPException(401, "AcuityFlow session changed; sign in and try again")
                with pool.connection() as conn:
                    user_id = require_actor(conn, session).user_id
                _save(pool, user_id, credentials, settings)
                from .canonical_github_sync import queue_login_sync

                queue_login_sync(pool, user_id)
                outcome = "linked"
            else:
                with pool.connection() as conn:
                    row = conn.execute(
                        "SELECT g.user_id FROM integration.github_users g "
                        "JOIN people.users u ON u.id=g.user_id AND u.status='active' "
                        "WHERE g.github_id=%s",
                        (int(credentials["id"]),),
                    ).fetchone()
                if not row:
                    raise HTTPException(403, "Sign in and link GitHub before using GitHub login")
                _save(pool, row[0], credentials, settings)
                session_data = login_user_id(pool, row[0], settings.session_ttl_minutes)
                from .canonical_github_sync import queue_login_sync

                queue_login_sync(pool, row[0])
                outcome = "signed_in"
            destination = f"{settings.frontend_origin}/?{urlencode({'github_auth': outcome})}#/github"
            install_url = app_install_url(settings.github_app_slug)
            if install_url:
                # A GitHub App token sees no repositories until the App is installed.
                # Send first-time users straight to GitHub's install page; its Setup
                # URL (/api/v2/github/setup) brings them back to the GitHub page.
                try:
                    if not has_installation(credentials["access_token"]):
                        destination = install_url
                except HTTPException:
                    pass
            result = RedirectResponse(destination)
            if session_data:
                session, csrf, _ = session_data
                result.set_cookie(
                    SESSION_COOKIE,
                    session,
                    path=API_PREFIX,
                    httponly=True,
                    secure=settings.cookie_secure,
                    samesite="lax",
                    max_age=settings.session_ttl_minutes * 60,
                )
                result.set_cookie(
                    CSRF_COOKIE,
                    csrf,
                    secure=settings.cookie_secure,
                    samesite="lax",
                    max_age=settings.session_ttl_minutes * 60,
                )
        except HTTPException as exc:
            result = RedirectResponse(
                f"{settings.frontend_origin}/?{urlencode({'github_auth': 'error', 'message': str(exc.detail)})}#/github"
            )
        result.delete_cookie(FLOW_COOKIE, path="/api/v2/auth/github")
        return result

    @router.get("/github/status")
    def status(actor: NativeActor = ACTOR_DEP, pool: ConnectionPool = POOL_DEP):
        connection_error = None
        try:
            _require_oauth_configuration(settings)
        except HTTPException as exc:
            connection_error = str(exc.detail)
        with pool.connection() as conn:
            row = conn.execute(
                "SELECT login,access_token IS NOT NULL FROM integration.github_users WHERE user_id=%s",
                (actor.user_id,),
            ).fetchone()
        return {
            "linked": bool(row),
            "authorized": bool(row and row[1]),
            "login": row[0] if row else None,
            "installUrl": app_install_url(settings.github_app_slug),
            "connectionError": connection_error,
        }

    @router.get("/github/setup")
    def setup(setup_action: str | None = None):
        """GitHub App Setup URL: GitHub redirects here after install or update."""
        outcome = "install_requested" if setup_action == "request" else "installed"
        return RedirectResponse(
            f"{settings.frontend_origin}/?{urlencode({'github_auth': outcome})}#/github"
        )

    @router.delete("/github/authorization")
    def disconnect(actor: NativeActor = ACTOR_DEP, pool: ConnectionPool = POOL_DEP):
        with pool.connection() as conn:
            conn.execute("DELETE FROM integration.github_users WHERE user_id=%s", (actor.user_id,))
        return {"status": "DISCONNECTED"}

    @router.get("/github/repositories")
    def repositories(actor: NativeActor = ACTOR_DEP, pool: ConnectionPool = POOL_DEP):
        return accessible_repositories(_token(pool, actor.user_id, settings))

    @router.get("/github/repository-work")
    def work_by_repository(
        response: Response,
        repository_id: Annotated[list[int], Query(min_length=1, max_length=4)],
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        response.headers["Cache-Control"] = "no-store"
        token = _token(pool, actor.user_id, settings)
        accessible = {repo["id"]: repo for repo in accessible_repositories(token)}
        selected = [accessible[repo_id] for repo_id in dict.fromkeys(repository_id)
                    if repo_id in accessible]
        with pool.connection() as conn:
            return cached_github.repository_previews(conn, selected)

    @router.get("/github/my-work/{kind}")
    def my_work(
        kind: Literal["issues", "pulls"],
        response: Response,
        page: int = Query(1, ge=1, le=10),
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        response.headers["Cache-Control"] = "no-store"
        token = _token(pool, actor.user_id, settings)
        repository_ids = [repo["id"] for repo in accessible_repositories(token)]
        with pool.connection() as conn:
            return cached_github.personal_work(conn, actor.user_id, repository_ids, kind, page)

    def repo_token(actor: NativeActor, pool: ConnectionPool, repository_id: int):
        token = _token(pool, actor.user_id, settings)
        return token, authorized_repo(token, repository_id)

    def reconcile_write(pool: ConnectionPool, actor: NativeActor, repository_id: int,
                        data_type: str, number: int | None = None) -> None:
        from .canonical_github_sync import queue_after_write

        queue_after_write(pool, actor.user_id, repository_id, data_type, number)

    @router.get("/github/repositories/{repository_id}/{kind}")
    def items(
        repository_id: int,
        kind: str,
        page: int = PAGE_DEP,
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        repo_token(actor, pool, repository_id)
        if kind not in {"issues", "pulls"}:
            raise HTTPException(422, "Unsupported GitHub resource")
        with pool.connection() as conn:
            return cached_github.repository_items(conn, repository_id, kind, page)

    @router.post("/github/repositories/{repository_id}/issues", status_code=201)
    def create_issue(
        repository_id: int,
        payload: IssueCreate,
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        token, repo = repo_token(actor, pool, repository_id)
        result = repository_action(
            token, repository_id, "POST", "issues", body=payload.model_dump(), repo=repo
        )
        reconcile_write(pool, actor, repository_id, "issues", result.get("number"))
        return result

    @router.patch("/github/repositories/{repository_id}/issues/{number}")
    def update_issue(
        repository_id: int,
        number: int,
        payload: IssueUpdate,
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        token, repo = repo_token(actor, pool, repository_id)
        result = repository_action(
            token,
            repository_id,
            "PATCH",
            "issues",
            number=number,
            body=payload.model_dump(exclude_unset=True),
            repo=repo,
        )
        reconcile_write(pool, actor, repository_id, "issues", number)
        return result

    @router.post("/github/repositories/{repository_id}/pulls", status_code=201)
    def create_pull(
        repository_id: int,
        payload: PullCreate,
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        token, repo = repo_token(actor, pool, repository_id)
        result = repository_action(
            token, repository_id, "POST", "pulls", body=payload.model_dump(), repo=repo
        )
        reconcile_write(pool, actor, repository_id, "pulls", result.get("number"))
        return result

    @router.patch("/github/repositories/{repository_id}/pulls/{number}")
    def update_pull(
        repository_id: int,
        number: int,
        payload: PullUpdate,
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        token, repo = repo_token(actor, pool, repository_id)
        result = repository_action(
            token,
            repository_id,
            "PATCH",
            "pulls",
            number=number,
            body=payload.model_dump(exclude_unset=True),
            repo=repo,
        )
        reconcile_write(pool, actor, repository_id, "pulls", number)
        return result

    @router.get("/github/repositories/{repository_id}/issues/{number}/comments")
    def comments(
        repository_id: int,
        number: int,
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        repo_token(actor, pool, repository_id)
        with pool.connection() as conn:
            return cached_github.repository_comments(conn, repository_id, number)

    @router.post("/github/repositories/{repository_id}/issues/{number}/comments", status_code=201)
    def create_comment(
        repository_id: int,
        number: int,
        payload: Comment,
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        token, repo = repo_token(actor, pool, repository_id)
        result = github_request(
            token,
            "POST",
            f"/repos/{repo['fullName']}/issues/{number}/comments",
            body=payload.model_dump(),
        )
        reconcile_write(pool, actor, repository_id, "comments", result.get("id"))
        return result

    @router.post("/github/repositories/{repository_id}/pulls/{number}/reviews", status_code=201)
    def review(
        repository_id: int,
        number: int,
        payload: Review,
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        token, repo = repo_token(actor, pool, repository_id)
        result = github_request(
            token,
            "POST",
            f"/repos/{repo['fullName']}/pulls/{number}/reviews",
            body=payload.model_dump(),
        )
        reconcile_write(pool, actor, repository_id, "reviews")
        return result

    @router.get("/github/repositories/{repository_id}/pulls/{number}/reviews")
    def reviews(repository_id: int, number: int,
                actor: NativeActor = ACTOR_DEP,
                pool: ConnectionPool = POOL_DEP):
        repo_token(actor, pool, repository_id)
        with pool.connection() as conn:
            return cached_github.pull_reviews(conn, repository_id, number)

    @router.get("/github/repositories/{repository_id}/pulls/{number}/review-comments")
    def review_comments(repository_id: int, number: int,
                        actor: NativeActor = ACTOR_DEP,
                        pool: ConnectionPool = POOL_DEP):
        repo_token(actor, pool, repository_id)
        with pool.connection() as conn:
            return cached_github.pull_review_comments(conn, repository_id, number)

    @router.post(
        "/github/repositories/{repository_id}/pulls/{number}/requested_reviewers", status_code=201
    )
    def request_reviewers(
        repository_id: int,
        number: int,
        payload: Reviewers,
        actor: NativeActor = ACTOR_DEP,
        pool: ConnectionPool = POOL_DEP,
    ):
        token, repo = repo_token(actor, pool, repository_id)
        result = github_request(
            token,
            "POST",
            f"/repos/{repo['fullName']}/pulls/{number}/requested_reviewers",
            body=payload.model_dump(),
        )
        reconcile_write(pool, actor, repository_id, "pulls", number)
        return result

    return router
