from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException

from .audit_service import append_audit
from .security import hash_password, token, token_digest, verify_password
from .services import find, now

ROLES = {"ADMIN", "MANAGER", "CONTRIBUTOR"}


def signup_organisation(store, name: str, email: str, organisation_name: str) -> dict:
    name = name.strip()
    email = email.strip().casefold()
    organisation_name = organisation_name.strip()
    if (
        not name
        or len(name) > 160
        or not organisation_name
        or len(organisation_name) > 160
        or len(email) > 320
        or "@" not in email
        or email.startswith("@")
        or email.endswith("@")
    ):
        raise HTTPException(422, "Valid name, organisation and email are required")
    stamp = now()
    organisation_id = str(uuid4())
    employee_id = str(uuid4())
    plaintext = token()
    with store.transaction() as tables:
        if any(
            row["email"].casefold() == email and row["status"] != "ACTIVE"
            for row in tables["users"]
        ):
            raise HTTPException(409, "Email has a pending account")
        tables["organisations"].append(
            {
                "id": organisation_id,
                "name": organisation_name,
                "slug": f"signup-{organisation_id[:12]}",
                "timezone": "Asia/Kolkata",
                "status": "PENDING_VERIFICATION",
            }
        )
        tables["employees"].append(
            {
                "id": employee_id,
                "organisation_id": organisation_id,
                "employee_no": "EMP-001",
                "display_name": name,
                "corporate_email": email,
                "employment_start": stamp.date().isoformat(),
                "employment_end": None,
                "status": "NOT_INVITED",
            }
        )
        tables["work_calendars"].append(
            {
                "id": str(uuid4()),
                "organisation_id": organisation_id,
                "name": "Default work week",
                "weekday_mask": [1, 2, 3, 4, 5],
                "timezone": "Asia/Kolkata",
                "work_minutes_per_day": 480,
            }
        )
        tables["organisation_settings"].append(
            {
                "id": str(uuid4()),
                "organisation_id": organisation_id,
                "working_minutes_per_day": 480,
                "allowed_channels": ["IN_APP"],
                "historical_review_access": True,
                "ai_enabled": True,
            }
        )
        issued = _issue_invitation_in_tables(
            tables,
            {"role": "ADMIN", "organisationId": organisation_id, "employeeId": employee_id},
            employee_id,
            "ADMIN",
            plaintext,
        )
        append_audit(
            tables,
            organisation_id,
            employee_id,
            "ORGANISATION_SIGNUP_REQUESTED",
            "organisation",
            organisation_id,
            after={"email": email},
            occurred_at=stamp,
        )
        return {"organisationId": organisation_id, "verification": issued}


def create_employee(store, actor: dict, name: str, email: str) -> dict:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin directory access required")
    name, email = name.strip(), email.strip().casefold()
    if (
        not name
        or len(name) > 160
        or len(email) > 320
        or "@" not in email
        or email.startswith("@")
        or email.endswith("@")
    ):
        raise HTTPException(422, "Valid name and email are required")
    with store.transaction() as tables:
        if any(
            row["organisation_id"] == actor["organisationId"]
            and row["corporate_email"].casefold() == email
            for row in tables["employees"]
        ):
            raise HTTPException(409, "Employee email already exists")
        existing_numbers = {
            row.get("employee_no")
            for row in tables["employees"]
            if row["organisation_id"] == actor["organisationId"]
        }
        number = 1
        while f"EMP-{number:03d}" in existing_numbers:
            number += 1
        employee = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "employee_no": f"EMP-{number:03d}",
            "display_name": name,
            "corporate_email": email,
            "employment_start": now().date().isoformat(),
            "employment_end": None,
            "status": "NOT_INVITED",
        }
        tables["employees"].append(employee)
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "EMPLOYEE_CREATED",
            "employee",
            employee["id"],
            after={"email": email},
        )
        return {
            "id": employee["id"],
            "name": name,
            "email": email,
            "status": "NOT_INVITED",
            "role": None,
        }


def issue_invitation(store, actor: dict, employee_id: str, role: str) -> dict:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin invitation required")
    if role not in ROLES:
        raise HTTPException(422, "Invalid role")
    plaintext = token()
    with store.transaction() as tables:
        return _issue_invitation_in_tables(tables, actor, employee_id, role, plaintext)


def issue_bulk_invitations(store, actor: dict, entries: list[dict]) -> list[dict]:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin invitation required")
    if not entries or len(entries) > 100:
        raise HTTPException(422, "Provide between 1 and 100 invitations")
    employee_ids = [entry["employee_id"] for entry in entries]
    if len(set(employee_ids)) != len(employee_ids):
        raise HTTPException(422, "Duplicate employee in invitation batch")
    if any(entry["role"] not in ROLES for entry in entries):
        raise HTTPException(422, "Invalid role")
    with store.transaction() as tables:
        return [
            _issue_invitation_in_tables(tables, actor, entry["employee_id"], entry["role"], token())
            for entry in entries
        ]


def _issue_invitation_in_tables(
    tables: dict, actor: dict, employee_id: str, role: str, plaintext: str
) -> dict:
    employee = find(tables["employees"], employee_id)
    if (
        not employee
        or employee["organisation_id"] != actor["organisationId"]
        or employee["status"] not in {"ACTIVE", "NOT_INVITED", "INVITED"}
    ):
        raise HTTPException(404, "Employee not found")
    if any(
        row["employee_id"] == employee_id
        and row["organisation_id"] == actor["organisationId"]
        and row["status"] == "ACTIVE"
        for row in tables["memberships"]
    ):
        raise HTTPException(409, "Employee already has active membership")
    pending = next(
        (
            row
            for row in tables["invitations"]
            if row["employee_id"] == employee_id
            and row["organisation_id"] == actor["organisationId"]
            and row["state"] == "ISSUED"
            and not row.get("revoked_at")
            and not row.get("accepted_at")
        ),
        None,
    )
    if pending:
        raise HTTPException(409, "An active invitation already exists")
    invitation = next(
        (
            row
            for row in tables["invitations"]
            if row["employee_id"] == employee_id and row["state"] == "NOT_ISSUED"
        ),
        None,
    )
    if not invitation:
        invitation = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "employee_id": employee_id,
        }
        tables["invitations"].append(invitation)
    invitation.update(
        {
            "email": employee["corporate_email"].casefold(),
            "intended_role": role,
            "token_hash": token_digest(plaintext),
            "expires_at": (now() + timedelta(days=7)).isoformat(),
            "accepted_at": None,
            "revoked_at": None,
            "invited_by": actor["employeeId"],
            "state": "ISSUED",
        }
    )
    append_audit(
        tables,
        actor["organisationId"],
        actor["employeeId"],
        "INVITATION_ISSUED",
        "invitation",
        invitation["id"],
        after={"employee_id": employee_id, "role": role},
    )
    return {
        "id": invitation["id"],
        "employeeId": employee_id,
        "email": invitation["email"],
        "role": role,
        "expiresAt": invitation["expires_at"],
        "demoToken": plaintext,
        "delivery": "LOCAL_ONLY",
    }


def invitation_for_token(tables: dict, plaintext: str) -> dict:
    digest = token_digest(plaintext)
    invitation = next(
        (row for row in tables["invitations"] if row.get("token_hash") == digest), None
    )
    if (
        not invitation
        or invitation["state"] != "ISSUED"
        or invitation.get("revoked_at")
        or invitation.get("accepted_at")
        or not invitation.get("expires_at")
        or now() >= datetime.fromisoformat(invitation["expires_at"])
    ):
        raise HTTPException(404, "Invitation unavailable")
    return invitation


def inspect_invitation(store, plaintext: str) -> dict:
    tables = store.snapshot()["tables"]
    invitation = invitation_for_token(tables, plaintext)
    organisation = find(tables["organisations"], invitation["organisation_id"])
    employee = find(tables["employees"], invitation["employee_id"])
    return {
        "organisationName": organisation["name"],
        "employeeName": employee["display_name"],
        "email": invitation["email"],
        "role": invitation["intended_role"],
        "expiresAt": invitation["expires_at"],
    }


def verify_signup(store, plaintext: str, email: str, password: str) -> dict:
    tables = store.snapshot()["tables"]
    invitation = invitation_for_token(tables, plaintext)
    organisation = find(tables["organisations"], invitation["organisation_id"])
    if organisation["status"] != "PENDING_VERIFICATION":
        raise HTTPException(404, "Signup verification unavailable")
    return accept_invitation(store, plaintext, email, password)


def accept_invitation(store, plaintext: str, email: str, password: str) -> dict:
    password_hash = hash_password(password)
    with store.transaction() as tables:
        invitation = invitation_for_token(tables, plaintext)
        if invitation["email"].casefold() != email.strip().casefold():
            raise HTTPException(403, "Invitation email mismatch")
        employee = find(tables["employees"], invitation["employee_id"])
        if not employee or employee["status"] not in {"ACTIVE", "NOT_INVITED", "INVITED"}:
            raise HTTPException(409, "Employee inactive")
        user = next(
            (
                row
                for row in tables["users"]
                if row["email"].casefold() == invitation["email"].casefold()
            ),
            None,
        )
        if user:
            if user["status"] != "ACTIVE" or not verify_password(
                password, user.get("password_hash")
            ):
                raise HTTPException(401, "Existing account password required")
        else:
            user = {
                "id": str(uuid4()),
                "email": invitation["email"],
                "password_hash": password_hash,
                "verified_at": now().isoformat(),
                "status": "ACTIVE",
            }
            tables["users"].append(user)
        if any(
            row["employee_id"] == employee["id"]
            and row["organisation_id"] == invitation["organisation_id"]
            and row["status"] == "ACTIVE"
            for row in tables["memberships"]
        ):
            raise HTTPException(409, "Membership already active")
        membership = {
            "id": str(uuid4()),
            "organisation_id": invitation["organisation_id"],
            "user_id": user["id"],
            "employee_id": employee["id"],
            "role": invitation["intended_role"],
            "status": "ACTIVE",
        }
        tables["memberships"].append(membership)
        employee["status"] = "ACTIVE"
        organisation = find(tables["organisations"], invitation["organisation_id"])
        if organisation["status"] == "PENDING_VERIFICATION":
            organisation["status"] = "ACTIVE"
        invitation["state"] = "ACCEPTED"
        invitation["accepted_at"] = now().isoformat()
        invitation["token_hash"] = None
        append_audit(
            tables,
            invitation["organisation_id"],
            employee["id"],
            "INVITATION_ACCEPTED",
            "invitation",
            invitation["id"],
            after={"employee_id": employee["id"], "role": membership["role"]},
        )
        return {
            "employeeId": employee["id"],
            "organisationId": invitation["organisation_id"],
            "role": membership["role"],
            "status": "ACCEPTED",
        }


def request_password_reset(store, email: str) -> dict:
    """Issue a local-only demo token; no email or external delivery occurs."""
    plaintext = token()
    with store.transaction() as tables:
        user = next(
            (
                row
                for row in tables["users"]
                if row["email"].casefold() == email.strip().casefold() and row["status"] == "ACTIVE"
            ),
            None,
        )
        if not user:
            return {"status": "REQUEST_ACCEPTED", "delivery": "LOCAL_ONLY", "demoToken": None}
        membership = next(
            (
                row
                for row in tables["memberships"]
                if row["user_id"] == user["id"] and row["status"] == "ACTIVE"
            ),
            None,
        )
        if not membership:
            return {"status": "REQUEST_ACCEPTED", "delivery": "LOCAL_ONLY", "demoToken": None}
        stamp = now()
        for prior in tables["password_reset_tokens"]:
            if prior["user_id"] == user["id"] and prior["state"] == "ISSUED":
                prior["state"] = "REVOKED"
                prior["revoked_at"] = stamp.isoformat()
        tables["password_reset_tokens"].append(
            {
                "id": str(uuid4()),
                "organisation_id": membership["organisation_id"],
                "user_id": user["id"],
                "token_digest": token_digest(plaintext),
                "expires_at": (stamp + timedelta(minutes=30)).isoformat(),
                "state": "ISSUED",
                "created_at": stamp.isoformat(),
                "used_at": None,
                "revoked_at": None,
            }
        )
        return {"status": "REQUEST_ACCEPTED", "delivery": "LOCAL_ONLY", "demoToken": plaintext}


def complete_password_reset(store, plaintext: str, password: str) -> dict:
    if len(password) < 12:
        raise HTTPException(422, "Password must have at least 12 characters")
    hashed = hash_password(password)
    with store.transaction() as tables:
        digest = token_digest(plaintext)
        reset = next(
            (row for row in tables["password_reset_tokens"] if row["token_digest"] == digest),
            None,
        )
        stamp = now()
        if (
            not reset
            or reset["state"] != "ISSUED"
            or datetime.fromisoformat(reset["expires_at"]) <= stamp
        ):
            raise HTTPException(404, "Password reset token unavailable")
        user = find(tables["users"], reset["user_id"])
        if not user or user["status"] != "ACTIVE":
            raise HTTPException(404, "Account unavailable")
        user["password_hash"] = hashed
        reset["state"] = "USED"
        reset["used_at"] = stamp.isoformat()
        reset["token_digest"] = None
        membership_ids = {
            row["id"] for row in tables["memberships"] if row["user_id"] == user["id"]
        }
        for session in tables["auth_sessions"]:
            if session["membership_id"] in membership_ids and not session.get("revoked_at"):
                session["revoked_at"] = stamp.isoformat()
        for membership in tables["memberships"]:
            if membership["user_id"] == user["id"]:
                append_audit(
                    tables,
                    membership["organisation_id"],
                    membership["employee_id"],
                    "PASSWORD_RESET_COMPLETED",
                    "user",
                    user["id"],
                    after={"sessions_revoked": True},
                    occurred_at=stamp,
                )
        return {"status": "PASSWORD_UPDATED", "sessionsRevoked": True}
