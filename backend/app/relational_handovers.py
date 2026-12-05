"""Atomic project-manager and department-lead handovers."""

from uuid import UUID

from fastapi import HTTPException
from psycopg import Connection

from .relational_identity import NativeActor, revoke_tokens
from .relational_work import audit, required, row, rows


def _active_membership(
    conn: Connection,
    *,
    project_id: UUID | None,
    unit_id: UUID | None,
    user_id: UUID | None = None,
    responsibility: bool = False,
) -> dict | None:
    role = "manager" if project_id else "lead"
    return row(
        conn,
        """
        SELECT id, user_id, role, valid_from, version FROM people.memberships
        WHERE project_id IS NOT DISTINCT FROM %s AND unit_id IS NOT DISTINCT FROM %s
          AND (%s::uuid IS NULL OR user_id = %s)
          AND (NOT %s OR role = %s)
          AND tstzrange(valid_from, valid_to, '[)') @> transaction_timestamp()
        """,
        (project_id, unit_id, user_id, user_id, responsibility, role),
    )


def _check_scope(
    conn: Connection, actor: NativeActor, project_id: UUID | None, unit_id: UUID | None
) -> UUID:
    if project_id:
        project = required(
            row(
                conn,
                "SELECT department_id,organisation_id FROM people.projects WHERE id = %s AND status = 'active' FOR UPDATE",
                (project_id,),
            ),
            "Active project",
        )
        if project["organisation_id"] != actor.organisation_id:
            raise HTTPException(404, "Active project not found")
        return project["department_id"]
    department = required(
        row(
            conn,
            "SELECT id,organisation_id FROM people.org_units WHERE id = %s AND kind = 'department' AND status = 'active' FOR UPDATE",
            (unit_id,),
        ),
        "Active department",
    )
    if department["organisation_id"] != actor.organisation_id:
        raise HTTPException(404, "Active department not found")
    return department["id"]


def _check_people(
    conn: Connection,
    actor: NativeActor,
    outgoing: UUID,
    incoming: UUID,
    department: UUID,
    *,
    emergency: bool,
) -> None:
    if outgoing == incoming:
        raise HTTPException(422, "Replacement must differ from the outgoing holder")
    people = rows(
        conn,
        """
        SELECT id, status,
               people.has_role(id, 'MANAGER', transaction_timestamp()) AS is_manager,
               people.has_role(id, 'ADMIN', transaction_timestamp()) AS is_admin
        FROM people.users WHERE id = ANY(%s) AND organisation_id=%s ORDER BY id FOR UPDATE
        """,
        ([outgoing, incoming], actor.organisation_id),
    )
    by_id = {person["id"]: person for person in people}
    replacement = by_id.get(incoming)
    if not replacement or replacement["status"] != "active":
        raise HTTPException(404, "Active replacement account not found")
    if emergency:
        if not replacement["is_admin"]:
            raise HTTPException(422, "Emergency replacement must hold an active Admin role")
        return
    if replacement["is_admin"] or not replacement["is_manager"]:
        raise HTTPException(422, "Normal replacement must hold the Manager role without Admin")
    if _active_membership(conn, project_id=None, unit_id=department, user_id=incoming) is None:
        raise HTTPException(422, "Replacement needs a department membership")


def _scope_feedback(
    conn: Connection, user_id: UUID, project_id: UUID | None, unit_id: UUID | None
) -> list[dict]:
    return rows(
        conn,
        """
        SELECT s.id, s.version, r.employee_id
        FROM review.review_submissions s
        JOIN review.reviews r ON r.id = s.review_id
        JOIN people.projects p ON p.id = s.project_id
        WHERE s.kind = 'feedback' AND s.assignee_id = %s AND s.submitted_at IS NULL
          AND (p.id = %s OR p.department_id = %s)
        ORDER BY s.id
        """,
        (user_id, project_id, unit_id),
    )


def _assign_membership(
    conn: Connection,
    actor: NativeActor,
    *,
    user_id: UUID,
    project_id: UUID | None,
    unit_id: UUID | None,
    role: str,
    handover_id: UUID | None,
    reason: str,
) -> None:
    added = row(
        conn,
        """
        INSERT INTO people.memberships
            (organisation_id,user_id, unit_id, unit_kind, project_id, role, actor_id, valid_from,
             emergency_handover_id)
        VALUES (%s,%s, %s, %s, %s, %s, %s, transaction_timestamp(), %s)
        RETURNING id, user_id, project_id, unit_id, role, valid_from, version
        """,
        (
            actor.organisation_id,
            user_id,
            unit_id,
            "department" if unit_id else None,
            project_id,
            role,
            actor.user_id,
            handover_id,
        ),
    )
    audit(conn, actor, "people.memberships", "handover_assigned", added, reason=reason)


def _close_membership(conn: Connection, actor: NativeActor, active: dict, reason: str) -> None:
    ended = row(
        conn,
        """
        UPDATE people.memberships
        SET valid_to = transaction_timestamp(), end_reason = %s,
            updated_at = transaction_timestamp(), version = version + 1
        WHERE id = %s
        RETURNING id, user_id, project_id, unit_id, role, valid_from, valid_to, version
        """,
        (reason, active["id"]),
    )
    audit(conn, actor, "people.memberships", "handover_ended", ended, before=active, reason=reason)


def _replace_responsibility(
    conn: Connection, actor: NativeActor, handover: dict, active: dict
) -> None:
    project_id, unit_id = handover["project_id"], handover["unit_id"]
    replacement = _active_membership(
        conn, project_id=project_id, unit_id=unit_id, user_id=handover["incoming_id"]
    )
    reason = handover["reason"]
    _close_membership(conn, actor, active, reason)
    if unit_id:
        # Ending a lead's responsibility preserves department membership for other work.
        _assign_membership(
            conn,
            actor,
            user_id=active["user_id"],
            project_id=None,
            unit_id=unit_id,
            role="member",
            handover_id=None,
            reason=reason,
        )
    if replacement:
        _close_membership(conn, actor, replacement, reason)
    _assign_membership(
        conn,
        actor,
        user_id=handover["incoming_id"],
        project_id=project_id,
        unit_id=unit_id,
        role="manager" if project_id else "lead",
        handover_id=handover["id"] if handover["is_emergency"] else None,
        reason=reason,
    )


def get_handover(conn: Connection, actor: NativeActor, handover_id: UUID) -> dict:
    handover = required(
        row(conn, "SELECT * FROM people.handovers WHERE id = %s", (handover_id,)), "Handover"
    )
    _check_scope(conn, actor, handover["project_id"], handover["unit_id"])
    if "ADMIN" not in actor.roles and actor.user_id not in {
        handover["incoming_id"],
        handover["outgoing_id"],
        handover["requested_by"],
    }:
        raise HTTPException(404, "Handover not found")
    handover["requirements"] = rows(
        conn,
        """
        SELECT hr.submission_id, s.submitted_at
        FROM people.handover_requirements hr
        JOIN review.review_submissions s ON s.id = hr.submission_id
        WHERE hr.handover_id = %s ORDER BY hr.submission_id
        """,
        (handover_id,),
    )
    return handover


def _pending_feedback(conn: Connection, handover: dict) -> bool:
    if conn.execute(
        """
        SELECT 1 FROM people.handover_requirements hr
        JOIN review.review_submissions s ON s.id = hr.submission_id
        WHERE hr.handover_id = %s AND s.submitted_at IS NULL LIMIT 1
        """,
        (handover["id"],),
    ).fetchone():
        return True
    return bool(
        _scope_feedback(conn, handover["outgoing_id"], handover["project_id"], handover["unit_id"])
    )


def _set_state(conn: Connection, actor: NativeActor, handover: dict, state: str) -> dict:
    fresh = row(
        conn,
        """
        UPDATE people.handovers
        SET state = %s, version = version + 1, updated_at = transaction_timestamp(),
            accepted_at = CASE WHEN %s = 'completed' THEN transaction_timestamp() ELSE accepted_at END,
            effective_at = CASE WHEN %s = 'completed' THEN transaction_timestamp() ELSE effective_at END
        WHERE id = %s RETURNING *
        """,
        (state, state, state, handover["id"]),
    )
    audit(conn, actor, "people.handovers", state, fresh, before=handover, reason=handover["reason"])
    return fresh


def request_handover(
    conn: Connection,
    actor: NativeActor,
    *,
    project_id: UUID | None,
    unit_id: UUID | None,
    incoming_id: UUID,
    reason: str,
    emergency: bool,
) -> dict:
    department = _check_scope(conn, actor, project_id, unit_id)
    active = required(
        _active_membership(conn, project_id=project_id, unit_id=unit_id, responsibility=True),
        "Current holder",
    )
    outgoing = active["user_id"]
    if "ADMIN" not in actor.roles and actor.user_id != outgoing:
        raise HTTPException(404, "Current holder not found")
    _check_people(conn, actor, outgoing, incoming_id, department, emergency=emergency)
    pending = row(
        conn,
        """
        SELECT * FROM people.handovers
        WHERE state = 'pending' AND project_id IS NOT DISTINCT FROM %s AND unit_id IS NOT DISTINCT FROM %s
        """,
        (project_id, unit_id),
    )
    if pending:
        if not emergency:
            raise HTTPException(409, "A handover is already pending for this scope")
        _set_state(conn, actor, pending, "cancelled")
    feedback = _scope_feedback(conn, outgoing, project_id, unit_id)
    if emergency and any(draft["employee_id"] == incoming_id for draft in feedback):
        raise HTTPException(422, "Emergency replacement cannot inherit feedback about themself")
    handover = row(
        conn,
        """
        INSERT INTO people.handovers
            (project_id, unit_id, outgoing_id, incoming_id, requested_by, state,
             reason, is_emergency, effective_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s,
                CASE WHEN %s THEN transaction_timestamp() END)
        RETURNING *
        """,
        (
            project_id,
            unit_id,
            outgoing,
            incoming_id,
            actor.user_id,
            "completed" if emergency else "pending",
            reason,
            emergency,
            emergency,
        ),
    )
    for draft in feedback:
        conn.execute(
            "INSERT INTO people.handover_requirements (handover_id, submission_id) VALUES (%s, %s)",
            (handover["id"], draft["id"]),
        )
    if emergency:
        _replace_responsibility(conn, actor, handover, active)
        revoke_tokens(conn, outgoing, ["session"])
        for draft in feedback:
            reassigned = row(
                conn,
                """
                UPDATE review.review_submissions
                SET assignee_id = %s, updated_at = transaction_timestamp(), version = version + 1
                WHERE id = %s RETURNING id, assignee_id, version
                """,
                (incoming_id, draft["id"]),
            )
            audit(
                conn,
                actor,
                "review.review_submissions",
                "emergency_reassigned",
                reassigned,
                before={"assignee_id": outgoing, "version": draft["version"]},
                reason=reason,
            )
    audit(
        conn,
        actor,
        "people.handovers",
        "emergency_completed" if emergency else "requested",
        handover,
        reason=reason,
    )
    return get_handover(conn, actor, handover["id"])


def resolve_handover(
    conn: Connection, actor: NativeActor, handover_id: UUID, version: int, *, accept: bool
) -> dict:
    handover = get_handover(conn, actor, handover_id)
    if handover["state"] != "pending" or handover["version"] != version:
        raise HTTPException(409, "Handover is stale or already resolved")
    if accept:
        if actor.user_id != handover["incoming_id"]:
            raise HTTPException(403, "Only the incoming manager may accept")
        project_id, unit_id = handover["project_id"], handover["unit_id"]
        department = _check_scope(conn, actor, project_id, unit_id)
        active = required(
            _active_membership(conn, project_id=project_id, unit_id=unit_id, responsibility=True),
            "Current holder",
        )
        if active["user_id"] != handover["outgoing_id"]:
            raise HTTPException(409, "Current holder has changed")
        _check_people(conn, actor, active["user_id"], actor.user_id, department, emergency=False)
        if _pending_feedback(conn, handover):
            raise HTTPException(
                409, "Required feedback must be submitted before accepting handover"
            )
        _replace_responsibility(conn, actor, handover, active)
    elif "ADMIN" not in actor.roles and actor.user_id != handover["requested_by"]:
        raise HTTPException(403, "Only the requester or an Admin may cancel")
    _set_state(conn, actor, handover, "completed" if accept else "cancelled")
    return get_handover(conn, actor, handover_id)
