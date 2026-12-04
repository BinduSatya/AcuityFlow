from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException

from .evidence_service import record_evidence
from .security import token, verify_password
from .session_token import issue_session, read_session


def find(rows: list[dict], key: str) -> dict | None:
    return next((row for row in rows if row["id"] == key), None)


def now() -> datetime:
    return datetime.now(UTC)


def actor_from_session(store, session_token: str | None, signing_secret: str) -> dict:
    claims = read_session(session_token, signing_secret)
    tables = store.snapshot()["tables"]
    membership = find(tables["memberships"], claims["membershipId"])
    employee = find(tables["employees"], membership["employee_id"]) if membership else None
    user = find(tables["users"], membership["user_id"]) if membership else None
    if (
        not membership
        or not employee
        or not user
        or membership["status"] != "ACTIVE"
        or employee["status"] != "ACTIVE"
        or user["status"] != "ACTIVE"
        or user.get("auth_version", 0) != claims["authVersion"]
        or user["id"] != claims["userId"]
        or employee["id"] != claims["employeeId"]
        or membership["organisation_id"] != claims["organisationId"]
        or membership["role"] != claims["role"]
        or user["email"] != claims["email"]
        or employee["display_name"] != claims["name"]
    ):
        raise HTTPException(401, "Session changed or account inactive")
    return {
        **{
            key: claims[key]
            for key in (
                "userId",
                "employeeId",
                "organisationId",
                "role",
                "membershipId",
                "email",
                "name",
            )
        },
        "memberships": [
            {
                "organisationId": row["organisation_id"],
                "membershipId": row["id"],
                "role": row["role"],
            }
            for row in tables["memberships"]
            if row["user_id"] == user["id"] and row["status"] == "ACTIVE"
        ],
    }


def login(
    store, email: str, password: str, ttl_minutes: int, signing_secret: str
) -> tuple[str, str, dict]:
    tables = store.snapshot()["tables"]
    user = next(
        (u for u in tables["users"] if u["email"].casefold() == email.strip().casefold()), None
    )
    if (
        not user
        or user["status"] != "ACTIVE"
        or not verify_password(password, user.get("password_hash"))
    ):
        raise HTTPException(401, "Invalid credentials")
    return login_user(store, user["id"], ttl_minutes, signing_secret)


def login_user(store, user_id: str, ttl_minutes: int, signing_secret: str) -> tuple[str, str, dict]:
    """Issue the ordinary AcuityFlow session for a verified local user."""
    tables = store.snapshot()["tables"]
    user = find(tables["users"], user_id)
    if not user or user["status"] != "ACTIVE":
        raise HTTPException(401, "Account inactive")
    membership = next(
        (m for m in tables["memberships"] if m["user_id"] == user_id and m["status"] == "ACTIVE"),
        None,
    )
    if not membership:
        raise HTTPException(401, "No active membership")
    employee = find(tables["employees"], membership["employee_id"])
    if not employee or employee["status"] != "ACTIVE":
        raise HTTPException(401, "Employee inactive")
    return _issue_for_membership(store, membership["id"], ttl_minutes, signing_secret)


def _issue_for_membership(store, membership_id, ttl_minutes, signing_secret):
    tables = store.snapshot()["tables"]
    membership = find(tables["memberships"], membership_id)
    user = find(tables["users"], membership["user_id"]) if membership else None
    employee = find(tables["employees"], membership["employee_id"]) if membership else None
    if (
        not membership
        or not user
        or not employee
        or membership["status"] != "ACTIVE"
        or user["status"] != "ACTIVE"
        or employee["status"] != "ACTIVE"
    ):
        raise HTTPException(401, "Membership inactive")
    csrf_token = token()
    session_token = issue_session(
        {
            "userId": user["id"],
            "employeeId": employee["id"],
            "organisationId": membership["organisation_id"],
            "membershipId": membership["id"],
            "role": membership["role"],
            "email": user["email"],
            "name": employee["display_name"],
            "authVersion": user.get("auth_version", 0),
        },
        csrf_token,
        signing_secret,
        ttl_minutes,
    )
    return session_token, csrf_token, actor_from_session(store, session_token, signing_secret)


def switch_organisation(
    store,
    actor: dict,
    current_token: str,
    organisation_id: str,
    ttl_minutes: int,
    signing_secret: str,
) -> tuple[str, str, dict]:
    current = actor_from_session(store, current_token, signing_secret)
    if current["membershipId"] != actor["membershipId"]:
        raise HTTPException(401, "Session changed")
    tables = store.snapshot()["tables"]
    membership = next(
        (
            row
            for row in tables["memberships"]
            if row["organisation_id"] == organisation_id
            and row["user_id"] == actor["userId"]
            and row["status"] == "ACTIVE"
        ),
        None,
    )
    if not membership:
        raise HTTPException(404, "Organisation membership not found")
    employee = find(tables["employees"], membership["employee_id"])
    if not employee or employee["status"] != "ACTIVE":
        raise HTTPException(403, "Employee inactive")
    with store.transaction() as rows:
        user = find(rows["users"], actor["userId"])
        target = find(rows["memberships"], membership["id"])
        if not user or user["status"] != "ACTIVE" or not target or target["status"] != "ACTIVE":
            raise HTTPException(401, "Membership inactive")
        user["auth_version"] = user.get("auth_version", 0) + 1
    return _issue_for_membership(store, membership["id"], ttl_minutes, signing_secret)


def revoke_user_tokens(store, user_id: str) -> None:
    """Invalidate every previously issued token for a user without a session table."""
    with store.transaction() as tables:
        user = find(tables["users"], user_id)
        if not user:
            raise HTTPException(401, "Account unavailable")
        user["auth_version"] = user.get("auth_version", 0) + 1


def active_project_grant(membership: dict, current: datetime | None = None) -> bool:
    current = current or now()
    return datetime.fromisoformat(membership["valid_from"]) <= current and (
        membership.get("valid_to") is None
        or current < datetime.fromisoformat(membership["valid_to"])
    )


def require_project(tables: dict, actor: dict, project_id: str, *, manage: bool = False) -> dict:
    project = find(tables["projects"], project_id)
    if not project or project["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Project not found")
    if actor["role"] == "ADMIN":
        return project
    membership = next(
        (
            m
            for m in tables["project_memberships"]
            if m["project_id"] == project_id
            and m["employee_id"] == actor["employeeId"]
            and active_project_grant(m)
        ),
        None,
    )
    if not membership or (manage and membership["project_role"] != "MANAGER"):
        raise HTTPException(404, "Project not found")
    return project


def project_ticket(tables: dict, actor: dict, ticket_id: str) -> tuple[dict, dict]:
    ticket = find(tables["tickets"], ticket_id)
    if not ticket or ticket["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Ticket not found")
    joins = [j for j in tables["project_tickets"] if j["ticket_id"] == ticket_id]
    for join in joins:
        try:
            require_project(tables, actor, join["project_id"])
            return ticket, join
        except HTTPException:
            pass
    raise HTTPException(404, "Ticket not found")


def ticket_view(tables: dict, ticket: dict, join: dict) -> dict:
    assignees = [
        a["employee_id"]
        for a in tables["ticket_assignments"]
        if a["project_ticket_id"] == join["id"] and a.get("ended_at") is None
    ]
    sprints = [
        s["sprint_id"]
        for s in tables["sprint_tickets"]
        if s["project_ticket_id"] == join["id"] and s.get("removed_at") is None
    ]
    return {
        "id": ticket["id"],
        "projectId": join["project_id"],
        "sprintId": sprints[-1] if sprints else None,
        "title": ticket["title"],
        "description": ticket.get("description"),
        "status": ticket["canonical_status"],
        "severity": ticket.get("severity"),
        "assigneeIds": assignees,
        "createdBy": ticket.get("created_by"),
        "version": ticket["version"],
        "sourceUrl": ticket.get("source_url"),
        "sync": ticket_sync_mode(tables, ticket),
    }


def ticket_sync_mode(tables: dict, ticket: dict) -> str:
    if not ticket.get("connection_id"):
        return "LOCAL"
    connection = find(tables["integration_connections"], ticket["connection_id"])
    if connection and connection["status"] == "ACTIVE" and connection["provider"] == "github":
        return "GITHUB" if connection["capabilities"].get("write_tickets") else "GITHUB_READ_ONLY"
    return "SIMULATED"


def update_ticket(
    store,
    actor: dict,
    ticket_id: str,
    expected_version: int,
    changes: dict,
    business_now: datetime,
    *,
    github_write=None,
) -> dict:
    if not changes:
        raise HTTPException(422, "No changes supplied")
    allowed = {"title", "description", "canonical_status", "blocker_reason"}
    if not set(changes) <= allowed:
        raise HTTPException(403, "Field is not editable")
    if "title" in changes and (
        not isinstance(changes["title"], str) or not changes["title"].strip()
    ):
        raise HTTPException(422, "Title is required")
    if "canonical_status" in changes and changes["canonical_status"] not in {
        "BACKLOG",
        "TODO",
        "IN_PROGRESS",
        "BLOCKED",
        "DONE",
        "HOLD",
    }:
        raise HTTPException(422, "Invalid ticket status")
    with store.transaction() as tables:
        ticket, join = project_ticket(tables, actor, ticket_id)
        if ticket["version"] != expected_version:
            raise HTTPException(409, "Ticket version conflict")
        assignees = [
            a["employee_id"]
            for a in tables["ticket_assignments"]
            if a["project_ticket_id"] == join["id"] and a.get("ended_at") is None
        ]
        if (
            actor["role"] != "ADMIN"
            and actor["employeeId"] not in assignees
            and ticket.get("created_by") != actor["employeeId"]
        ):
            require_project(tables, actor, join["project_id"], manage=True)
        active_memberships = [
            s
            for s in tables["sprint_tickets"]
            if s["project_ticket_id"] == join["id"] and s.get("removed_at") is None
        ]
        if active_memberships and all(
            find(tables["sprints"], s["sprint_id"])["state"] == "CLOSED" for s in active_memberships
        ):
            raise HTTPException(409, "Closed sprint ticket requires an amendment")
        if ticket.get("connection_id"):
            connection = find(tables["integration_connections"], ticket["connection_id"])
            if connection["status"] == "ACTIVE" and connection["provider"] == "github":
                if not github_write or not connection["capabilities"].get("write_tickets"):
                    raise HTTPException(403, "GitHub writes are disabled for this connection")
                return github_write(tables, actor, ticket, join, changes)
            identity = next(
                (
                    identity
                    for identity in tables["employee_identities"]
                    if identity["employee_id"] == actor["employeeId"]
                    and identity["connection_id"] == connection["id"]
                    and identity.get("verified_at")
                ),
                None,
            )
            if (
                connection["status"] != "SIMULATED"
                or not connection["capabilities"].get("write_tickets")
                or not identity
            ):
                raise HTTPException(403, "Simulated provider write permission unavailable")
            remote = next(
                (
                    r
                    for r in tables["provider_simulated_records"]
                    if r["connection_id"] == connection["id"]
                    and r["external_id"] == ticket["external_id"]
                    and r["resource_type"] == "ticket"
                ),
                None,
            )
            if not remote:
                raise HTTPException(409, "Simulated remote record missing")
            if any(
                command
                for command in tables["outbox"]
                if command.get("ticket_id") == ticket_id and command["status"] == "PENDING"
            ):
                raise HTTPException(409, "Ticket already has a pending simulated write")
            command_id = str(uuid4())
            tables["outbox"].append(
                {
                    "id": command_id,
                    "organisation_id": actor["organisationId"],
                    "connection_id": connection["id"],
                    "ticket_id": ticket_id,
                    "project_id": join["project_id"],
                    "actor_id": actor["employeeId"],
                    "expected_version": expected_version,
                    "expected_remote_version": remote["payload"].get("version"),
                    "changes": changes,
                    "status": "PENDING",
                    "created_at": business_now.isoformat(),
                    "processed_at": None,
                    "error": None,
                }
            )
            return {
                "status": "PENDING_SIMULATED_SYNC",
                "commandId": command_id,
                "ticket": ticket_view(tables, ticket, join),
            }
        before = {key: ticket.get(key) for key in changes}
        ticket.update(changes)
        ticket["version"] += 1
        ticket["source_updated_at"] = business_now.isoformat()
        event_id = str(uuid4())
        tables["ticket_events"].append(
            {
                "id": event_id,
                "organisation_id": actor["organisationId"],
                "ticket_id": ticket_id,
                "project_ticket_id": join["id"],
                "event_type": "LOCAL_UPDATE",
                "actor_employee_id": actor["employeeId"],
                "before": before,
                "after": changes,
                "occurred_at": business_now.isoformat(),
                "ingested_at": now().isoformat(),
            }
        )
        if changes.get("canonical_status") == "DONE" and before.get("canonical_status") != "DONE":
            for employee_id in assignees:
                record_evidence(
                    tables,
                    actor["organisationId"],
                    employee_id,
                    join["project_id"],
                    active_memberships[-1]["sprint_id"] if active_memberships else None,
                    ticket_id,
                    "TASK_DELIVERY",
                    business_now,
                    "ticket_events",
                    event_id,
                    ticket["version"],
                    f"Ticket {ticket_id} moved to DONE; completion impact is unverified.",
                )
        tables["audit_events"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "actor_id": actor["employeeId"],
                "action": "TICKET_UPDATED",
                "entity_type": "ticket",
                "entity_id": ticket_id,
                "before": {"field_names": sorted(changes)},
                "after": {"version": ticket["version"]},
                "occurred_at": business_now.isoformat(),
                "correlation_id": event_id,
                "reason": "API update",
            }
        )
        result = ticket_view(tables, ticket, join)
    return result


def refresh_simulated_project(store, actor: dict, project_id: str, business_now: datetime) -> dict:
    """Refresh linked tickets from provider fixtures without processing outbound writes."""
    with store.transaction() as tables:
        require_project(tables, actor, project_id)
        org_id = actor["organisationId"]
        simulated = {
            row["id"]
            for row in tables["integration_connections"]
            if row["organisation_id"] == org_id and row["status"] == "SIMULATED"
        }
        links = {
            row["connection_id"]
            for row in tables["project_connections"]
            if row["project_id"] == project_id
        } & simulated
        if not links:
            raise HTTPException(404, "Project has no simulated integration")
        fixtures = {
            (row["connection_id"], row["external_id"]): row["payload"]
            for row in tables["provider_simulated_records"]
            if row["organisation_id"] == org_id
            and row["connection_id"] in links
            and row["resource_type"] == "ticket"
        }
        fields = (
            "title",
            "description",
            "canonical_status",
            "raw_status",
            "severity",
            "source_updated_at",
            "blocker_reason",
        )
        checked = updated = 0
        for join in tables["project_tickets"]:
            if join["project_id"] != project_id or join["organisation_id"] != org_id:
                continue
            ticket = find(tables["tickets"], join["ticket_id"])
            if not ticket or ticket["organisation_id"] != org_id:
                continue
            source = fixtures.get((ticket.get("connection_id"), ticket.get("external_id")))
            if source is None:
                continue
            checked += 1
            source_time = source.get("source_updated_at")
            local_time = ticket.get("source_updated_at")
            if (
                source_time
                and local_time
                and (datetime.fromisoformat(source_time) < datetime.fromisoformat(local_time))
            ):
                continue
            changes = {
                field: source[field]
                for field in fields
                if field in source and source[field] != ticket.get(field)
            }
            if not changes:
                continue
            before = {field: ticket.get(field) for field in changes}
            ticket.update(changes)
            ticket["version"] += 1
            tables["ticket_events"].append(
                {
                    "id": str(uuid4()),
                    "organisation_id": org_id,
                    "project_ticket_id": join["id"],
                    "ticket_id": ticket["id"],
                    "event_type": "SIMULATED_PROVIDER_REFRESH",
                    "actor_employee_id": actor["employeeId"],
                    "before": before,
                    "after": changes,
                    "occurred_at": source_time or business_now.isoformat(),
                    "ingested_at": now().isoformat(),
                }
            )
            updated += 1
        return {"mode": "SIMULATED", "checked": checked, "updated": updated}


def sync_simulated(store, actor: dict, connection_id: str, business_now: datetime) -> dict:
    with store.transaction() as tables:
        connection = find(tables["integration_connections"], connection_id)
        if (
            not connection
            or connection["organisation_id"] != actor["organisationId"]
            or connection["status"] != "SIMULATED"
        ):
            raise HTTPException(404, "Simulated connection not found")
        project_ids = {
            pc["project_id"]
            for pc in tables["project_connections"]
            if pc["connection_id"] == connection_id
        }
        if not project_ids:
            raise HTTPException(404, "No project connection")
        for project_id in project_ids:
            require_project(tables, actor, project_id, manage=True)
        applied, conflicts = [], []
        for command in tables["outbox"]:
            if command.get("connection_id") != connection_id or command["status"] != "PENDING":
                continue
            ticket = find(tables["tickets"], command["ticket_id"])
            join = next(
                row
                for row in tables["project_tickets"]
                if row["ticket_id"] == ticket["id"] and row["project_id"] == command["project_id"]
            )
            active_memberships = [
                row
                for row in tables["sprint_tickets"]
                if row["project_ticket_id"] == join["id"] and row.get("removed_at") is None
            ]
            if active_memberships and all(
                find(tables["sprints"], row["sprint_id"])["state"] == "CLOSED"
                for row in active_memberships
            ):
                command["status"] = "CONFLICT"
                command["error"] = "Ticket belongs to a closed sprint"
                command["processed_at"] = business_now.isoformat()
                conflicts.append(command["id"])
                continue
            remote = next(
                (
                    r
                    for r in tables["provider_simulated_records"]
                    if r["connection_id"] == connection_id
                    and r["external_id"] == ticket["external_id"]
                    and r["resource_type"] == "ticket"
                ),
                None,
            )
            if (
                not remote
                or ticket["version"] != command["expected_version"]
                or remote["payload"].get("version") != command["expected_remote_version"]
            ):
                command["status"] = "CONFLICT"
                command["error"] = "Remote or local version changed"
                command["processed_at"] = business_now.isoformat()
                conflicts.append(command["id"])
                continue
            before = {key: ticket.get(key) for key in command["changes"]}
            ticket.update(command["changes"])
            if "canonical_status" in command["changes"]:
                ticket["raw_status"] = command["changes"]["canonical_status"]
            ticket["version"] += 1
            ticket["source_updated_at"] = business_now.isoformat()
            remote["payload"].update(command["changes"])
            if "canonical_status" in command["changes"]:
                remote["payload"]["raw_status"] = command["changes"]["canonical_status"]
            remote["payload"]["version"] = remote["payload"].get("version", 1) + 1
            remote["payload"]["source_updated_at"] = ticket["source_updated_at"]
            command["status"] = "APPLIED_SIMULATED"
            command["processed_at"] = business_now.isoformat()
            event_id = str(uuid4())
            tables["ticket_events"].append(
                {
                    "id": event_id,
                    "organisation_id": actor["organisationId"],
                    "ticket_id": ticket["id"],
                    "event_type": "SIMULATED_PROVIDER_UPDATE",
                    "actor_employee_id": command["actor_id"],
                    "before": before,
                    "after": command["changes"],
                    "occurred_at": ticket["source_updated_at"],
                    "ingested_at": now().isoformat(),
                }
            )
            if (
                command["changes"].get("canonical_status") == "DONE"
                and before.get("canonical_status") != "DONE"
            ):
                join = next(
                    row
                    for row in tables["project_tickets"]
                    if row["ticket_id"] == ticket["id"]
                    and row["project_id"] == command["project_id"]
                )
                assignees = {
                    row["employee_id"]
                    for row in tables["ticket_assignments"]
                    if row["project_ticket_id"] == join["id"] and row.get("ended_at") is None
                }
                for employee_id in assignees:
                    record_evidence(
                        tables,
                        actor["organisationId"],
                        employee_id,
                        command["project_id"],
                        None,
                        ticket["id"],
                        "TASK_DELIVERY",
                        datetime.fromisoformat(ticket["source_updated_at"]),
                        "ticket_events",
                        event_id,
                        ticket["version"],
                        f"Ticket {ticket['id']} moved to DONE in simulated provider state; impact is unverified.",
                    )
            tables["audit_events"].append(
                {
                    "id": str(uuid4()),
                    "organisation_id": actor["organisationId"],
                    "actor_id": command["actor_id"],
                    "action": "SIMULATED_TICKET_WRITE_APPLIED",
                    "entity_type": "ticket",
                    "entity_id": ticket["id"],
                    "before": {"field_names": sorted(command["changes"])},
                    "after": {"version": ticket["version"]},
                    "occurred_at": business_now.isoformat(),
                    "correlation_id": command["id"],
                    "reason": "Simulated provider reconciliation",
                }
            )
            applied.append(command["id"])
        connection["last_success_at"] = business_now.isoformat()
        return {"mode": "SIMULATED", "applied": applied, "conflicts": conflicts}
