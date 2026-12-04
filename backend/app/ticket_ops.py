from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException

from .evidence_service import record_evidence
from .services import active_project_grant, find, project_ticket, require_project, ticket_view


def _manual_ticket(tables: dict, actor: dict, ticket_id: str, *, manage: bool = False):
    ticket, join = project_ticket(tables, actor, ticket_id)
    if ticket.get("connection_id"):
        raise HTTPException(409, "This operation is unavailable for provider tickets")
    if manage:
        require_project(tables, actor, join["project_id"], manage=True)
    return ticket, join


def list_comments(store, actor: dict, ticket_id: str) -> list[dict]:
    tables = store.snapshot()["tables"]
    _manual_ticket(tables, actor, ticket_id)
    return [
        {
            "id": row["id"],
            "ticketId": row["ticket_id"],
            "authorEmployeeId": row["author_employee_id"],
            "body": row["body"],
            "postedAt": row["posted_at"],
        }
        for row in sorted(
            tables["ticket_comments"], key=lambda item: (item["posted_at"], item["id"])
        )
        if row["ticket_id"] == ticket_id
    ]


def add_comment(store, actor: dict, ticket_id: str, body: str, business_now: datetime) -> dict:
    if not body.strip():
        raise HTTPException(422, "Comment is required")
    with store.transaction() as tables:
        ticket, join = _manual_ticket(tables, actor, ticket_id)
        stamp = business_now.isoformat()
        comment = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "ticket_id": ticket_id,
            "author_employee_id": actor["employeeId"],
            "external_comment_id": None,
            "body": body.strip(),
            "posted_at": stamp,
            "edited_at": None,
            "source_url": None,
            "version": 1,
        }
        tables["ticket_comments"].append(comment)
        record_evidence(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            join["project_id"],
            None,
            ticket_id,
            "TICKET_COMMENT",
            business_now,
            "ticket_comments",
            comment["id"],
            comment["version"],
            comment["body"],
        )
        tables["ticket_events"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "ticket_id": ticket_id,
                "project_ticket_id": join["id"],
                "event_type": "COMMENT_ADDED",
                "actor_employee_id": actor["employeeId"],
                "before": {},
                "after": {"comment_id": comment["id"]},
                "occurred_at": stamp,
                "ingested_at": stamp,
            }
        )
        ticket["version"] += 1
        return {
            "id": comment["id"],
            "ticketId": ticket_id,
            "authorEmployeeId": actor["employeeId"],
            "body": comment["body"],
            "postedAt": stamp,
            "ticketVersion": ticket["version"],
        }


def assign_ticket(
    store,
    actor: dict,
    ticket_id: str,
    expected_version: int,
    employee_ids: list[str],
    business_now: datetime,
) -> dict:
    if len(employee_ids) != len(set(employee_ids)):
        raise HTTPException(422, "Duplicate assignee")
    with store.transaction() as tables:
        ticket, join = _manual_ticket(tables, actor, ticket_id, manage=True)
        if ticket["version"] != expected_version:
            raise HTTPException(409, "Ticket version conflict")
        if any(
            membership["project_ticket_id"] == join["id"]
            and membership.get("removed_at") is None
            and find(tables["sprints"], membership["sprint_id"])["state"] == "CLOSED"
            for membership in tables["sprint_tickets"]
        ):
            raise HTTPException(409, "Closed sprint ticket requires an amendment")
        for employee_id in employee_ids:
            employee = find(tables["employees"], employee_id)
            if not employee or employee["organisation_id"] != actor["organisationId"]:
                raise HTTPException(404, "Employee not found")
            if not any(
                membership["project_id"] == join["project_id"]
                and membership["employee_id"] == employee_id
                and active_project_grant(membership)
                for membership in tables["project_memberships"]
            ):
                raise HTTPException(422, "Assignee is not an active project member")
        active = {
            row["employee_id"]: row
            for row in tables["ticket_assignments"]
            if row["project_ticket_id"] == join["id"] and row.get("ended_at") is None
        }
        if set(active) == set(employee_ids):
            return ticket_view(tables, ticket, join)
        stamp = business_now.isoformat()
        event_id = str(uuid4())
        for employee_id, row in active.items():
            if employee_id not in employee_ids:
                row["ended_at"] = stamp
        for employee_id in employee_ids:
            if employee_id not in active:
                tables["ticket_assignments"].append(
                    {
                        "id": str(uuid4()),
                        "organisation_id": actor["organisationId"],
                        "project_ticket_id": join["id"],
                        "employee_id": employee_id,
                        "assigned_by_employee_id": actor["employeeId"],
                        "assigned_at": stamp,
                        "ended_at": None,
                        "source_event_id": event_id,
                    }
                )
        tables["ticket_events"].append(
            {
                "id": event_id,
                "organisation_id": actor["organisationId"],
                "ticket_id": ticket_id,
                "project_ticket_id": join["id"],
                "event_type": "ASSIGNEES_CHANGED",
                "actor_employee_id": actor["employeeId"],
                "before": {"assignee_ids": sorted(active)},
                "after": {"assignee_ids": sorted(employee_ids)},
                "occurred_at": stamp,
                "ingested_at": stamp,
            }
        )
        ticket["version"] += 1
        return ticket_view(tables, ticket, join)


def list_dependencies(store, actor: dict, ticket_id: str) -> list[dict]:
    tables = store.snapshot()["tables"]
    project_ticket(tables, actor, ticket_id)
    visible = []
    for row in tables["ticket_dependencies"]:
        if row["from_ticket_id"] != ticket_id or row.get("valid_to") is not None:
            continue
        try:
            project_ticket(tables, actor, row["to_ticket_id"])
        except HTTPException:
            continue
        visible.append(row)
    return visible


def add_dependency(
    store,
    actor: dict,
    ticket_id: str,
    blocked_by_id: str,
    expected_version: int,
    business_now: datetime,
) -> dict:
    if ticket_id == blocked_by_id:
        raise HTTPException(422, "A ticket cannot depend on itself")
    with store.transaction() as tables:
        ticket, join = _manual_ticket(tables, actor, ticket_id, manage=True)
        target, target_join = project_ticket(tables, actor, blocked_by_id)
        if join["project_id"] != target_join["project_id"]:
            raise HTTPException(422, "Dependency must be in the same project")
        if ticket["version"] != expected_version:
            raise HTTPException(409, "Ticket version conflict")
        active = [row for row in tables["ticket_dependencies"] if row.get("valid_to") is None]
        if any(
            row["from_ticket_id"] == ticket_id and row["to_ticket_id"] == target["id"]
            for row in active
        ):
            raise HTTPException(409, "Dependency already exists")
        edges = {}
        for row in active:
            edges.setdefault(row["from_ticket_id"], set()).add(row["to_ticket_id"])
        frontier = [blocked_by_id]
        visited = set()
        while frontier:
            current = frontier.pop()
            if current == ticket_id:
                raise HTTPException(422, "Dependency would create a cycle")
            if current in visited:
                continue
            visited.add(current)
            frontier.extend(edges.get(current, ()))
        stamp = business_now.isoformat()
        dependency = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "from_ticket_id": ticket_id,
            "to_ticket_id": blocked_by_id,
            "relation": "BLOCKED_BY",
            "source": "LOCAL",
            "valid_from": stamp,
            "valid_to": None,
        }
        tables["ticket_dependencies"].append(dependency)
        tables["ticket_events"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "ticket_id": ticket_id,
                "project_ticket_id": join["id"],
                "event_type": "DEPENDENCY_ADDED",
                "actor_employee_id": actor["employeeId"],
                "before": {},
                "after": {"dependency_id": dependency["id"], "blocked_by_id": blocked_by_id},
                "occurred_at": stamp,
                "ingested_at": stamp,
            }
        )
        ticket["version"] += 1
        return {**dependency, "ticketVersion": ticket["version"]}


def remove_dependency(
    store,
    actor: dict,
    ticket_id: str,
    dependency_id: str,
    expected_version: int,
    business_now: datetime,
) -> dict:
    with store.transaction() as tables:
        ticket, join = _manual_ticket(tables, actor, ticket_id, manage=True)
        if ticket["version"] != expected_version:
            raise HTTPException(409, "Ticket version conflict")
        row = find(tables["ticket_dependencies"], dependency_id)
        if (
            not row
            or row["from_ticket_id"] != ticket_id
            or row["organisation_id"] != actor["organisationId"]
        ):
            raise HTTPException(404, "Dependency not found")
        if row["source"] != "LOCAL" or row.get("valid_to") is not None:
            raise HTTPException(409, "Dependency cannot be removed")
        stamp = business_now.isoformat()
        row["valid_to"] = stamp
        tables["ticket_events"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "ticket_id": ticket_id,
                "project_ticket_id": join["id"],
                "event_type": "DEPENDENCY_REMOVED",
                "actor_employee_id": actor["employeeId"],
                "before": {"dependency_id": row["id"], "blocked_by_id": row["to_ticket_id"]},
                "after": {},
                "occurred_at": stamp,
                "ingested_at": stamp,
            }
        )
        ticket["version"] += 1
        return {**row, "ticketVersion": ticket["version"]}
