"""Organisation-scoped identity, sessions and effective permissions in PostgreSQL."""

import hmac
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar
from uuid import UUID

from fastapi import HTTPException
from psycopg import Connection, errors
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .security import hash_password, token, token_digest, verify_password

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
DUMMY_PASSWORD_HASH = "scrypt$32768$8$1$" + "00" * 16 + "$" + "00" * 64
PEOPLE_WRITE_LOCK = 867530926
T = TypeVar("T")


@dataclass(frozen=True)
class NativeActor:
    user_id: UUID
    email: str
    name: str
    roles: tuple[str, ...]
    permissions: tuple[str, ...]
    organisation_id: UUID | None = None

    def require(self, permission: str, *, role: str | None = None) -> None:
        if permission not in self.permissions or (role is not None and role not in self.roles):
            raise HTTPException(403, "Permission denied")

    def public(self) -> dict:
        return {
            "userId": self.user_id,
            "email": self.email,
            "name": self.name,
            "roles": self.roles,
            "permissions": self.permissions,
            "organisationId": self.organisation_id,
        }


def normalized_email(email: str) -> str:
    value = email.strip().casefold()
    if len(value) > 254 or not EMAIL_PATTERN.fullmatch(value):
        raise HTTPException(422, "Enter a valid email address")
    return value


def require_actor(
    conn: Connection,
    session_token: str | None,
    *,
    csrf_token: str | None = None,
) -> NativeActor:
    if not session_token:
        raise HTTPException(401, "Authentication required")
    row = conn.execute(
        """
        WITH authenticated_user AS (
            SELECT u.id, u.email, u.display_name, t.details->>'csrf_hash' AS csrf_hash,
                   u.organisation_id
            FROM people.auth_tokens t JOIN people.users u ON u.id = t.user_id
            WHERE t.token_hash = %s AND t.kind = 'session' AND t.revoked_at IS NULL
              AND t.expires_at > transaction_timestamp() AND u.status = 'active'
        ), effective_roles AS (
            SELECT r.id, r.code
            FROM people.user_roles ur JOIN people.roles r ON r.id = ur.role_id
            JOIN authenticated_user u ON u.id = ur.user_id
            WHERE r.organisation_id=u.organisation_id AND r.is_active
              AND tstzrange(ur.valid_from, ur.valid_to, '[)') @>
                transaction_timestamp()
        )
        SELECT id, email, display_name, csrf_hash,
            ARRAY(SELECT code FROM effective_roles ORDER BY code),
            ARRAY(
                SELECT DISTINCT p.code FROM effective_roles r
                JOIN people.role_permissions rp ON rp.role_id = r.id
                JOIN people.permissions p ON p.id = rp.permission_id
                ORDER BY p.code
            ), organisation_id
        FROM authenticated_user
        """,
        (token_digest(session_token),),
    ).fetchone()
    if row is None:
        raise HTTPException(401, "Session expired")
    user_id, email, name, csrf_hash, roles, permissions, organisation_id = row
    if csrf_token is not None and (
        not csrf_hash or not hmac.compare_digest(csrf_hash, token_digest(csrf_token))
    ):
        raise HTTPException(403, "CSRF rejected")
    return NativeActor(user_id, email, name, tuple(roles), tuple(permissions), organisation_id)


def lock_people(conn: Connection) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (PEOPLE_WRITE_LOCK,))


def people_change(pool: ConnectionPool, mutate: Callable[[Connection], T]) -> T:
    for attempt in range(3):
        try:
            with pool.connection() as conn:
                conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
                lock_people(conn)
                return mutate(conn)
        except (errors.SerializationFailure, errors.DeadlockDetected) as exc:
            if attempt == 2:
                raise HTTPException(409, "Concurrent change. Retry the request.") from exc
        except errors.CheckViolation as exc:
            raise HTTPException(409, "Change conflicts with an active responsibility") from exc
    raise AssertionError("Transaction retry loop exhausted")


def audit_identity(
    conn: Connection,
    *,
    entity: str,
    entity_id: UUID,
    event: str,
    actor_id: UUID | None,
    reason: str,
    before: dict | None = None,
    after: dict | None = None,
    version: int = 1,
) -> None:
    conn.execute(
        """
        INSERT INTO ops.history (
            entity_kind, entity_id, entity_revision, event_type, actor_id, occurred_at,
            reason, before_data, after_data
        )
        VALUES (%s, %s, %s, %s, %s, transaction_timestamp(), %s, %s, %s)
        """,
        (
            entity,
            entity_id,
            version,
            event,
            actor_id,
            reason,
            Jsonb(before or {}),
            Jsonb(after or {}),
        ),
    )


def _issue_token(
    conn: Connection,
    user_id: UUID,
    kind: str,
    lifetime_seconds: int,
    *,
    invited_by: UUID | None = None,
    details: dict | None = None,
) -> str:
    plaintext = token()
    conn.execute(
        """
        INSERT INTO people.auth_tokens
            (user_id, kind, token_hash, expires_at, invited_by, details)
        VALUES (%s, %s, %s, transaction_timestamp() + make_interval(secs => %s), %s, %s)
        """,
        (
            user_id,
            kind,
            token_digest(plaintext),
            lifetime_seconds,
            invited_by,
            Jsonb(details or {}),
        ),
    )
    return plaintext


def login(
    pool: ConnectionPool, email: str, password: str, ttl_minutes: int
) -> tuple[str, str, NativeActor]:
    with pool.connection() as conn:
        row = conn.execute(
            """
            SELECT id, password_hash FROM people.users
            WHERE lower(email) = %s AND status = 'active' FOR UPDATE
            """,
            (normalized_email(email),),
        ).fetchone()
        if (
            not verify_password(password, (row[1] if row else None) or DUMMY_PASSWORD_HASH)
            or not row
        ):
            raise HTTPException(401, "Invalid credentials")
        csrf = token()
        session = _issue_token(
            conn, row[0], "session", ttl_minutes * 60, details={"csrf_hash": token_digest(csrf)}
        )
        conn.execute(
            """
            UPDATE people.users SET last_login_at = transaction_timestamp(),
                updated_at = transaction_timestamp(), version = version + 1 WHERE id = %s
            """,
            (row[0],),
        )
        return session, csrf, require_actor(conn, session)


def login_user_id(
    pool: ConnectionPool, user_id: UUID, ttl_minutes: int
) -> tuple[str, str, NativeActor]:
    """Issue a native session for a GitHub identity already linked to an active user."""
    with pool.connection() as conn:
        user = conn.execute(
            "SELECT id FROM people.users WHERE id=%s AND status='active' FOR UPDATE", (user_id,)
        ).fetchone()
        if not user:
            raise HTTPException(403, "AcuityFlow account is inactive")
        csrf = token()
        session = _issue_token(
            conn, user_id, "session", ttl_minutes * 60, details={"csrf_hash": token_digest(csrf)}
        )
        conn.execute(
            "UPDATE people.users SET last_login_at=transaction_timestamp(), "
            "updated_at=transaction_timestamp(), version=version+1 WHERE id=%s",
            (user_id,),
        )
        return session, csrf, require_actor(conn, session)


def logout(pool: ConnectionPool, session: str, csrf: str) -> None:
    with pool.connection() as conn:
        require_actor(conn, session, csrf_token=csrf)
        conn.execute(
            """
            UPDATE people.auth_tokens SET revoked_at = transaction_timestamp(),
                updated_at = transaction_timestamp(), version = version + 1
            WHERE token_hash = %s AND kind = 'session' AND revoked_at IS NULL
            """,
            (token_digest(session),),
        )


def revoke_tokens(conn: Connection, user_id: UUID, kinds: list[str]) -> None:
    conn.execute(
        """
        UPDATE people.auth_tokens SET revoked_at = transaction_timestamp(),
            updated_at = transaction_timestamp(), version = version + 1
        WHERE user_id = %s AND kind = ANY(%s) AND revoked_at IS NULL AND used_at IS NULL
        """,
        (user_id, kinds),
    )


def issue_invitation(
    pool: ConnectionPool,
    session: str,
    csrf: str,
    *,
    email: str,
    employee_no: str,
    display_name: str,
    role_code: str,
    reason: str,
) -> dict:
    email = normalized_email(email)

    def mutate(conn: Connection) -> dict:
        admin = require_actor(conn, session, csrf_token=csrf)
        admin.require("rbac.manage", role="ADMIN")
        row = conn.execute(
            """
            INSERT INTO people.users (organisation_id, employee_no, email, display_name, status)
            VALUES (%s, %s, %s, %s, 'invited') ON CONFLICT DO NOTHING RETURNING id
            """,
            (admin.organisation_id, employee_no, email, display_name),
        ).fetchone()
        if row is None:
            raise HTTPException(409, "Email address or employee number is already in use")
        user_id = row[0]
        grant_role_in_transaction(conn, user_id, role_code, admin.user_id, reason)
        plaintext = _issue_token(conn, user_id, "invite", 7 * 86400, invited_by=admin.user_id)
        audit_identity(
            conn,
            entity="people.users",
            entity_id=user_id,
            event="invited",
            actor_id=admin.user_id,
            reason=reason,
            after={"status": "invited"},
        )
        return {"userId": user_id, "invitationToken": plaintext, "expiresInSeconds": 7 * 86400}

    return people_change(pool, mutate)


def issue_password_reset(
    pool: ConnectionPool, session: str, csrf: str, user_id: UUID, reason: str
) -> tuple[dict, str]:
    def mutate(conn: Connection) -> tuple[dict, str]:
        admin = require_actor(conn, session, csrf_token=csrf)
        admin.require("rbac.manage", role="ADMIN")
        account = conn.execute(
            "SELECT email FROM people.users WHERE id = %s AND organisation_id=%s AND status = 'active' FOR UPDATE",
            (user_id, admin.organisation_id),
        ).fetchone()
        if account is None:
            raise HTTPException(404, "Active account not found")
        revoke_tokens(conn, user_id, ["reset"])
        plaintext = _issue_token(conn, user_id, "reset", 900, invited_by=admin.user_id)
        audit_identity(
            conn,
            entity="people.users",
            entity_id=user_id,
            event="password_reset_issued",
            actor_id=admin.user_id,
            reason=reason,
        )
        issued = {"userId": user_id, "resetToken": plaintext, "expiresInSeconds": 900}
        return issued, account[0]

    return people_change(pool, mutate)


def consume_credential(pool: ConnectionPool, plaintext: str, password: str, kind: str) -> dict:
    expected_status = "invited" if kind == "invite" else "active"

    def mutate(conn: Connection) -> dict:
        row = conn.execute(
            """
            SELECT t.id, u.id FROM people.auth_tokens t
            JOIN people.users u ON u.id = t.user_id
            WHERE t.token_hash = %s AND t.kind = %s AND t.revoked_at IS NULL
              AND t.used_at IS NULL AND t.expires_at > transaction_timestamp()
              AND u.status = %s
            FOR UPDATE OF t, u
            """,
            (token_digest(plaintext), kind, expected_status),
        ).fetchone()
        if row is None:
            raise HTTPException(400, "Token is invalid or expired")
        token_id, user_id = row
        encoded = hash_password(password)
        version = conn.execute(
            """
            UPDATE people.users SET password_hash = %s, status = 'active',
                updated_at = transaction_timestamp(), version = version + 1
            WHERE id = %s RETURNING version
            """,
            (encoded, user_id),
        ).fetchone()[0]
        conn.execute(
            """
            UPDATE people.auth_tokens SET used_at = transaction_timestamp(),
                updated_at = transaction_timestamp(), version = version + 1 WHERE id = %s
            """,
            (token_id,),
        )
        revoke_tokens(conn, user_id, ["session", "invite", "reset"])
        audit_identity(
            conn,
            entity="people.users",
            entity_id=user_id,
            event="invitation_accepted" if kind == "invite" else "password_reset",
            actor_id=user_id,
            reason="One-time credential redeemed",
            version=version,
        )
        return {"userId": user_id, "status": "active"}

    return people_change(pool, mutate)


def grant_role_in_transaction(
    conn: Connection, user_id: UUID, role_code: str, assigned_by: UUID | None, reason: str
) -> UUID:
    user_org = conn.execute(
        "SELECT organisation_id FROM people.users WHERE id=%s", (user_id,)
    ).fetchone()
    if user_org is None:
        raise HTTPException(404, "Account not found")
    role = conn.execute(
        "SELECT id FROM people.roles WHERE organisation_id=%s AND code=%s AND is_active",
        (user_org[0], role_code),
    ).fetchone()
    if role is None:
        raise HTTPException(404, "Active role not found")
    role_id = role[0]
    try:
        row = conn.execute(
            """
            INSERT INTO people.user_roles (organisation_id,user_id, role_id, assigned_by)
            VALUES (%s,%s, %s, %s) RETURNING id
            """,
            (user_org[0], user_id, role_id, assigned_by),
        ).fetchone()
    except errors.ExclusionViolation as exc:
        raise HTTPException(409, "Role overlaps an existing assignment") from exc
    assignment_id = row[0]
    audit_identity(
        conn,
        entity="people.user_roles",
        entity_id=assignment_id,
        event="granted",
        actor_id=assigned_by,
        reason=reason,
        after={"userId": str(user_id), "role": role_code},
    )
    return assignment_id


def change_assignment(
    pool: ConnectionPool,
    session: str,
    csrf: str,
    *,
    user_id: UUID,
    role_code: str,
    reason: str,
    revoke: bool,
) -> UUID:
    def mutate(conn: Connection) -> UUID:
        admin = require_actor(conn, session, csrf_token=csrf)
        admin.require("rbac.manage", role="ADMIN")
        if user_id == admin.user_id:
            raise HTTPException(403, "Administrators cannot change their own roles")
        if not conn.execute(
            "SELECT 1 FROM people.users WHERE id = %s AND organisation_id=%s",
            (user_id, admin.organisation_id),
        ).fetchone():
            raise HTTPException(404, "Account not found")
        if not revoke:
            return grant_role_in_transaction(conn, user_id, role_code, admin.user_id, reason)
        row = conn.execute(
            """
            UPDATE people.user_roles ur SET valid_to = transaction_timestamp()
            FROM people.roles r
            WHERE ur.user_id = %s AND ur.role_id = r.id AND r.organisation_id=%s AND r.code = %s
              AND tstzrange(ur.valid_from, ur.valid_to, '[)') @> transaction_timestamp()
            RETURNING ur.id
            """,
            (user_id, admin.organisation_id, role_code),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Current role assignment not found")
        revoke_tokens(conn, user_id, ["session"])
        assignment_id = row[0]
        audit_identity(
            conn,
            entity="people.user_roles",
            entity_id=assignment_id,
            event="revoked",
            actor_id=admin.user_id,
            reason=reason,
            before={"userId": str(user_id), "role": role_code},
        )
        return assignment_id

    return people_change(pool, mutate)


def list_roles(pool: ConnectionPool, actor: NativeActor) -> list[dict]:
    actor.require("rbac.manage", role="ADMIN")
    with pool.connection() as conn:
        rows = conn.execute(
            """
            SELECT r.code, r.name, r.is_system, r.is_active, r.version, ARRAY(
                SELECT p.code FROM people.role_permissions rp
                JOIN people.permissions p ON p.id = rp.permission_id
                WHERE rp.role_id = r.id ORDER BY p.code
            )
            FROM people.roles r WHERE r.organisation_id=%s ORDER BY r.code
            """,
            (actor.organisation_id,),
        ).fetchall()
    return [
        {
            "code": code,
            "name": name,
            "system": system,
            "active": active,
            "version": version,
            "permissions": permissions,
        }
        for code, name, system, active, version, permissions in rows
    ]


def list_accounts(pool: ConnectionPool, actor: NativeActor, limit: int, offset: int) -> list[dict]:
    actor.require("org.manage", role="ADMIN")
    with pool.connection() as conn:
        rows = conn.execute(
            """
            SELECT id, employee_no, display_name, email, status, version
            FROM people.users WHERE organisation_id=%s
            ORDER BY employee_no, id LIMIT %s OFFSET %s
            """,
            (actor.organisation_id, limit, offset),
        ).fetchall()
    return [
        {
            "userId": user_id,
            "employeeNo": employee_no,
            "name": name,
            "email": email,
            "status": status,
            "version": version,
        }
        for user_id, employee_no, name, email, status, version in rows
    ]


def create_role(
    pool: ConnectionPool, session: str, csrf: str, code: str, name: str, reason: str
) -> dict:
    def mutate(conn: Connection) -> dict:
        admin = require_actor(conn, session, csrf_token=csrf)
        admin.require("rbac.manage", role="ADMIN")
        row = conn.execute(
            """
            INSERT INTO people.roles (organisation_id,code, name) VALUES (%s,%s, %s)
            ON CONFLICT (organisation_id,code) DO NOTHING RETURNING id
            """,
            (admin.organisation_id, code, name),
        ).fetchone()
        if row is None:
            raise HTTPException(409, "Role code already exists")
        audit_identity(
            conn,
            entity="people.roles",
            entity_id=row[0],
            event="created",
            actor_id=admin.user_id,
            reason=reason,
            after={"code": code, "name": name},
        )
        return {"code": code, "name": name, "active": True, "version": 1, "permissions": []}

    return people_change(pool, mutate)


def change_role_permissions(
    pool: ConnectionPool,
    session: str,
    csrf: str,
    role_code: str,
    permission_codes: list[str],
    active: bool,
    version: int,
    reason: str,
) -> dict:
    def mutate(conn: Connection) -> dict:
        admin = require_actor(conn, session, csrf_token=csrf)
        admin.require("rbac.manage", role="ADMIN")
        role = conn.execute(
            "SELECT id, is_system, is_active, version FROM people.roles WHERE organisation_id=%s AND code = %s FOR UPDATE",
            (admin.organisation_id, role_code),
        ).fetchone()
        if role is None:
            raise HTTPException(404, "Role not found")
        role_id, is_system, was_active, current_version = role
        if is_system or role_code in admin.roles:
            raise HTTPException(403, "Role is protected from this change")
        if current_version != version:
            raise HTTPException(409, "Role version is stale")
        desired_rows = conn.execute(
            "SELECT code, id FROM people.permissions WHERE code = ANY(%s)", (permission_codes,)
        ).fetchall()
        desired = dict(desired_rows)
        if desired.keys() != set(permission_codes):
            raise HTTPException(422, "Unknown permission code")
        previous = dict(
            conn.execute(
                """
            SELECT p.code, p.id FROM people.role_permissions rp
            JOIN people.permissions p ON p.id = rp.permission_id WHERE rp.role_id = %s
            """,
                (role_id,),
            ).fetchall()
        )
        conn.execute(
            "DELETE FROM people.role_permissions WHERE role_id = %s AND permission_id = ANY(%s::uuid[])",
            (role_id, [previous[code] for code in previous.keys() - desired.keys()]),
        )
        for code in sorted(desired.keys() - previous.keys()):
            conn.execute(
                "INSERT INTO people.role_permissions (organisation_id,role_id, permission_id, granted_by) VALUES (%s,%s, %s, %s)",
                (admin.organisation_id, role_id, desired[code], admin.user_id),
            )
        conn.execute(
            """
            UPDATE people.roles SET is_active = %s, updated_at = transaction_timestamp(),
                version = version + 1 WHERE id = %s
            """,
            (active, role_id),
        )
        after = {"code": role_code, "active": active, "permissions": sorted(desired)}
        audit_identity(
            conn,
            entity="people.roles",
            entity_id=role_id,
            event="permissions_changed",
            actor_id=admin.user_id,
            reason=reason,
            version=version + 1,
            before={"code": role_code, "active": was_active, "permissions": sorted(previous)},
            after=after,
        )
        return {**after, "version": version + 1}

    return people_change(pool, mutate)


def bootstrap_admin(
    conn: Connection,
    *,
    email: str,
    employee_no: str,
    display_name: str,
    password_hash: str,
    operator: str,
    organisation_slug: str = "default",
    organisation_name: str | None = None,
) -> UUID:
    lock_people(conn)
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", organisation_slug):
        raise ValueError("Organisation slug must use lowercase letters, numbers, and hyphens")
    organisation = conn.execute(
        "SELECT id, name FROM people.organisations WHERE slug=%s FOR UPDATE",
        (organisation_slug,),
    ).fetchone()
    if organisation is None:
        if organisation_slug == "default":
            raise ValueError("Default organisation is missing; apply the latest migrations")
        organisation_id = conn.execute(
            "INSERT INTO people.organisations (slug,name) VALUES (%s,%s) RETURNING id",
            (organisation_slug, organisation_name or organisation_slug.replace("-", " ").title()),
        ).fetchone()[0]
        default_org = UUID("00000000-0000-4000-8000-000000000001")
        roles = conn.execute(
            """INSERT INTO people.roles
                (organisation_id,code,name,description,is_system,is_active)
                SELECT %s,code,name,description,is_system,is_active FROM people.roles
                WHERE organisation_id=%s AND is_system RETURNING id,code""",
            (organisation_id, default_org),
        ).fetchall()
        for role_id, code in roles:
            conn.execute(
                """INSERT INTO people.role_permissions (organisation_id,role_id,permission_id)
                   SELECT %s,%s,rp.permission_id FROM people.role_permissions rp
                   JOIN people.roles source ON source.id=rp.role_id
                   WHERE source.organisation_id=%s AND source.code=%s""",
                (organisation_id, role_id, default_org, code),
            )
    else:
        organisation_id = organisation[0]
        if organisation_name is not None and organisation_name != organisation[1]:
            raise ValueError("Organisation slug already exists with a different name")
    if conn.execute(
        """
        SELECT 1 FROM people.user_roles ur JOIN people.roles r ON r.id = ur.role_id
        JOIN people.users u ON u.id=ur.user_id
        WHERE r.code = 'ADMIN' AND r.organisation_id=%s AND u.organisation_id=%s LIMIT 1
        """,
        (organisation_id, organisation_id),
    ).fetchone():
        raise ValueError("An Admin has already been created")
    row = conn.execute(
        """
        INSERT INTO people.users (organisation_id,email, employee_no, display_name, password_hash, status)
        VALUES (%s,%s, %s, %s, %s, 'active')
        ON CONFLICT DO NOTHING RETURNING id
        """,
        (organisation_id, normalized_email(email), employee_no, display_name, password_hash),
    ).fetchone()
    if row is None:
        raise ValueError("Email address or employee number is already in use")
    user_id = row[0]
    grant_role_in_transaction(conn, user_id, "ADMIN", None, f"First Admin bootstrap by {operator}")
    audit_identity(
        conn,
        entity="people.users",
        entity_id=user_id,
        event="bootstrap_admin",
        actor_id=None,
        reason=f"First Admin bootstrap by {operator}",
        after={"status": "active"},
    )
    return user_id


def change_account_status(
    pool: ConnectionPool,
    session: str,
    csrf: str,
    user_id: UUID,
    status: str,
    version: int,
    reason: str,
) -> dict:
    def mutate(conn: Connection) -> dict:
        admin = require_actor(conn, session, csrf_token=csrf)
        admin.require("rbac.manage", role="ADMIN")
        if user_id == admin.user_id:
            raise HTTPException(403, "Administrators cannot change their own account status")
        account = conn.execute(
            "SELECT status, version FROM people.users WHERE id = %s AND organisation_id=%s FOR UPDATE",
            (user_id, admin.organisation_id),
        ).fetchone()
        if account is None:
            raise HTTPException(404, "Account not found")
        before, current_version = account
        if current_version != version or before not in {"active", "inactive"}:
            raise HTTPException(409, "Account version or state is stale")
        if before == status:
            return {"userId": user_id, "status": status, "version": current_version}
        if (
            status == "inactive"
            and conn.execute(
                """
            SELECT 1 FROM people.memberships
            WHERE organisation_id=%s AND user_id = %s AND role IN ('manager', 'lead')
              AND (valid_to IS NULL OR valid_to > transaction_timestamp())
            LIMIT 1
            """,
                (admin.organisation_id, user_id),
            ).fetchone()
        ):
            raise HTTPException(409, "Transfer this account's responsibilities before disabling it")
        conn.execute(
            """
            UPDATE people.users SET status = %s, version = version + 1,
                updated_at = transaction_timestamp() WHERE id = %s
            """,
            (status, user_id),
        )
        if status == "inactive":
            revoke_tokens(conn, user_id, ["session", "reset"])
        audit_identity(
            conn,
            entity="people.users",
            entity_id=user_id,
            event="status_changed",
            actor_id=admin.user_id,
            reason=reason,
            before={"status": before},
            after={"status": status},
            version=version + 1,
        )
        return {"userId": user_id, "status": status, "version": version + 1}

    return people_change(pool, mutate)
