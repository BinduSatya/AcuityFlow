from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .audit_service import append_audit
from .delivery import active_worklogs, calculate_capacity
from .services import active_project_grant, find, require_project, ticket_view


def sprint_rows(tables: dict, sprint_id: str) -> list[tuple[dict, dict, dict]]:
    result = []
    for member in tables["sprint_tickets"]:
        if member["sprint_id"] != sprint_id or member.get("removed_at") is not None:
            continue
        join = find(tables["project_tickets"], member["project_ticket_id"])
        ticket = find(tables["tickets"], join["ticket_id"])
        result.append((member, join, ticket))
    return result


def list_sprint_tickets(store, actor: dict, sprint_id: str) -> list[dict]:
    tables = store.snapshot()["tables"]
    sprint = find(tables["sprints"], sprint_id)
    if not sprint or sprint["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Sprint not found")
    require_project(tables, actor, sprint["project_id"])
    return [
        {
            **ticket_view(tables, ticket, join),
            "remainingMinutes": member.get("remaining_minutes"),
            "remainingVersion": member.get("remaining_version", 1),
            "estimateMinutes": member.get("current_estimate_minutes"),
        }
        for member, join, ticket in sprint_rows(tables, sprint_id)
    ]


def update_remaining_effort(
    store,
    actor: dict,
    sprint_id: str,
    ticket_id: str,
    expected_version: int,
    remaining_minutes: int,
    business_now: datetime,
) -> dict:
    with store.transaction() as tables:
        sprint = find(tables["sprints"], sprint_id)
        if not sprint or sprint["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Sprint not found")
        require_project(tables, actor, sprint["project_id"])
        if sprint["state"] != "ACTIVE":
            raise HTTPException(409, "Remaining effort requires an active sprint")
        matched = next(
            (
                (member, join, ticket)
                for member, join, ticket in sprint_rows(tables, sprint_id)
                if ticket["id"] == ticket_id
            ),
            None,
        )
        if not matched:
            raise HTTPException(404, "Sprint ticket not found")
        member, join, ticket = matched
        if member.get("remaining_version", 1) != expected_version:
            raise HTTPException(409, "Remaining effort version conflict")
        if ticket["canonical_status"] == "DONE" and remaining_minutes != 0:
            raise HTTPException(422, "Completed ticket must have zero remaining effort")
        if actor["role"] != "ADMIN":
            project_manager = any(
                row["project_id"] == sprint["project_id"]
                and row["employee_id"] == actor["employeeId"]
                and row["project_role"] == "MANAGER"
                and active_project_grant(row)
                for row in tables["project_memberships"]
            )
            assigned = any(
                row["project_ticket_id"] == join["id"]
                and row["employee_id"] == actor["employeeId"]
                and row.get("ended_at") is None
                for row in tables["ticket_assignments"]
            )
            if not project_manager and not assigned:
                raise HTTPException(
                    403, "Only an assignee or project manager can update remaining effort"
                )
        before = member.get("remaining_minutes")
        member["remaining_minutes"] = remaining_minutes
        member["remaining_version"] = expected_version + 1
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REMAINING_EFFORT_UPDATED",
            "sprint_ticket",
            member["id"],
            before={"remaining_minutes": before},
            after={"remaining_minutes": remaining_minutes, "version": member["remaining_version"]},
            occurred_at=business_now,
        )
        return member


def sprint_facts(tables: dict, sprint: dict) -> dict:
    rows = sprint_rows(tables, sprint["id"])
    closed = sprint["state"] == "CLOSED"
    done = sum(
        (member["outcome"] == "COMPLETED") if closed else (ticket["canonical_status"] == "DONE")
        for member, _, ticket in rows
    )
    blocked = (
        None if closed else sum(ticket["canonical_status"] == "BLOCKED" for _, _, ticket in rows)
    )
    committed = len(rows)
    snapshots = [
        snap
        for snap in tables["sprint_daily_snapshots"]
        if snap["sprint_id"] == sprint["id"]
        and snap["unit"] == "HOURS"
        and snap.get("freshness") == "LOCAL_CLOSURE"
    ]
    if closed and snapshots:
        final = snapshots[-1]
        remaining, burned = final["remaining"], final["burned_minutes"]
    else:
        remaining = sum(
            0 if ticket["canonical_status"] == "DONE" else max(0, row["remaining_minutes"] or 0)
            for row, _, ticket in rows
        )
        burned = sum(
            log["minutes"]
            for log in active_worklogs(tables)
            if log.get("sprint_id") == sprint["id"]
        )
    return {
        "sprintId": sprint["id"],
        "state": sprint["state"],
        "committedTickets": committed,
        "doneTickets": done,
        "blockedTickets": blocked,
        "completionPct": (done * 100 / committed) if committed else None,
        "remainingMinutes": remaining,
        "burnedMinutes": burned,
    }


def create_sprint(
    store, actor: dict, project_id: str, name: str, start: date, end: date, release: date
) -> dict:
    if not name.strip() or end < start or release < start:
        raise HTTPException(422, "Invalid sprint dates")
    with store.transaction() as tables:
        project = require_project(tables, actor, project_id, manage=True)
        if project["provider_type"] != "manual":
            raise HTTPException(409, "Use provider iteration mapping for connected projects")
        if any(
            s["project_id"] == project_id
            and s["state"] in {"PLANNED", "ACTIVE"}
            and not (end.isoformat() < s["start_date"] or start.isoformat() > s["end_date"])
            for s in tables["sprints"]
        ):
            raise HTTPException(409, "Sprint dates overlap an open sprint")
        row = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "project_id": project_id,
            "external_iteration_id": None,
            "name": name.strip(),
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "release_date": release.isoformat(),
            "state": "PLANNED",
            "baseline_at": None,
            "closed_at": None,
            "closed_by": None,
            "closure_version": 0,
            "version": 1,
        }
        tables["sprints"].append(row)
        return row


def add_ticket(
    store,
    actor: dict,
    sprint_id: str,
    ticket_id: str,
    estimate_minutes: int,
    business_now: datetime,
) -> dict:
    if estimate_minutes < 0:
        raise HTTPException(422, "Estimate must be nonnegative")
    with store.transaction() as tables:
        sprint = find(tables["sprints"], sprint_id)
        if not sprint or sprint["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Sprint not found")
        require_project(tables, actor, sprint["project_id"], manage=True)
        if sprint["state"] not in {"PLANNED", "ACTIVE"}:
            raise HTTPException(409, "Sprint cannot accept tickets")
        join = next(
            (
                j
                for j in tables["project_tickets"]
                if j["ticket_id"] == ticket_id and j["project_id"] == sprint["project_id"]
            ),
            None,
        )
        if not join:
            raise HTTPException(404, "Ticket not found in project")
        if any(
            m["sprint_id"] == sprint_id
            and m["project_ticket_id"] == join["id"]
            and m.get("removed_at") is None
            for m in tables["sprint_tickets"]
        ):
            raise HTTPException(409, "Ticket is already in sprint")
        row = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "sprint_id": sprint_id,
            "project_ticket_id": join["id"],
            "added_at": business_now.isoformat(),
            "removed_at": None,
            "baseline_estimate_minutes": estimate_minutes if sprint["state"] == "PLANNED" else None,
            "current_estimate_minutes": estimate_minutes,
            "remaining_minutes": estimate_minutes,
            "outcome": None,
            "spillover_reason": None,
            "prior_membership_id": None,
        }
        tables["sprint_tickets"].append(row)
        sprint["version"] += 1
        return row


def start_sprint(store, actor: dict, sprint_id: str, business_now: datetime) -> dict:
    with store.transaction() as tables:
        sprint = find(tables["sprints"], sprint_id)
        if not sprint or sprint["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Sprint not found")
        require_project(tables, actor, sprint["project_id"], manage=True)
        if sprint["state"] != "PLANNED":
            raise HTTPException(409, "Sprint is not planned")
        sprint["state"] = "ACTIVE"
        sprint["baseline_at"] = business_now.isoformat()
        sprint["version"] += 1
        rows = sprint_rows(tables, sprint_id)
        for unit, baseline in (
            ("TICKETS", len(rows)),
            ("HOURS", sum(row["baseline_estimate_minutes"] or 0 for row, _, _ in rows)),
        ):
            tables["sprint_daily_snapshots"].append(
                {
                    "id": str(uuid4()),
                    "organisation_id": actor["organisationId"],
                    "sprint_id": sprint_id,
                    "employee_id": None,
                    "local_date": business_now.astimezone(
                        ZoneInfo(find(tables["projects"], sprint["project_id"])["timezone"])
                    )
                    .date()
                    .isoformat(),
                    "unit": unit,
                    "baseline": baseline,
                    "scope_added": 0,
                    "scope_removed": 0,
                    "remaining": baseline,
                    "closed_count": 0,
                    "burned_minutes": 0,
                    "capacity_minutes": 0,
                    "version": 1,
                    "as_of": business_now.isoformat(),
                    "freshness": "LOCAL",
                }
            )
        return sprint


def close_sprint(
    store, actor: dict, sprint_id: str, business_now: datetime, exception_reason: str | None
) -> dict:
    with store.transaction() as tables:
        sprint = find(tables["sprints"], sprint_id)
        if not sprint or sprint["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Sprint not found")
        require_project(tables, actor, sprint["project_id"], manage=True)
        if sprint["state"] not in {"ACTIVE", "ENDED_AWAITING_CLOSURE"}:
            raise HTTPException(409, "Sprint is not open for closure")
        timezone = ZoneInfo(find(tables["projects"], sprint["project_id"])["timezone"])
        if business_now.astimezone(timezone).date() < date.fromisoformat(sprint["end_date"]):
            raise HTTPException(409, "Sprint end date has not passed")
        rows = sprint_rows(tables, sprint_id)
        terminal_outcomes = {"DONE": "COMPLETED", "DROPPED": "DROPPED", "HOLD": "HOLD"}
        unresolved = [
            ticket["id"]
            for _, _, ticket in rows
            if ticket["canonical_status"] not in terminal_outcomes
        ]
        reason = (exception_reason or "").strip()
        if unresolved and not reason:
            raise HTTPException(422, "Unresolved tickets require a closure reason")
        for member, _, ticket in rows:
            member["outcome"] = terminal_outcomes.get(ticket["canonical_status"], "SPILLOVER")
            member["spillover_reason"] = reason if member["outcome"] == "SPILLOVER" else None
        facts = sprint_facts(tables, sprint)
        prior_state = sprint["state"]
        sprint["state"] = "CLOSED"
        sprint["closed_at"] = business_now.isoformat()
        sprint["closed_by"] = actor["employeeId"]
        sprint["closure_version"] += 1
        sprint["version"] += 1
        memberships = [row for row in tables["sprint_tickets"] if row["sprint_id"] == sprint_id]
        added = [row for row in memberships if row.get("baseline_estimate_minutes") is None]
        removed = [row for row in memberships if row.get("removed_at") is not None]
        remaining_minutes = sum(
            member.get("remaining_minutes") or 0
            for member, _, _ in rows
            if member["outcome"] == "SPILLOVER"
        )
        capacity = sum(
            calculate_capacity(tables, row)["availableMinutes"]
            for row in tables["sprint_capacity"]
            if row["sprint_id"] == sprint_id
        )
        local_date = business_now.astimezone(timezone).date().isoformat()
        for unit, remaining, scope_added, scope_removed in (
            ("TICKETS", len(unresolved), len(added), len(removed)),
            (
                "HOURS",
                remaining_minutes,
                sum(row.get("current_estimate_minutes") or 0 for row in added),
                sum(row.get("current_estimate_minutes") or 0 for row in removed),
            ),
        ):
            team_snapshots = [
                snapshot
                for snapshot in tables["sprint_daily_snapshots"]
                if snapshot["sprint_id"] == sprint_id
                and snapshot["unit"] == unit
                and snapshot.get("employee_id") is None
            ]
            previous_versions = [
                s["version"] for s in team_snapshots if s["local_date"] == local_date
            ]
            tables["sprint_daily_snapshots"].append(
                {
                    "id": str(uuid4()),
                    "organisation_id": actor["organisationId"],
                    "sprint_id": sprint_id,
                    "employee_id": None,
                    "local_date": local_date,
                    "unit": unit,
                    "baseline": team_snapshots[0]["baseline"] if team_snapshots else 0,
                    "scope_added": scope_added,
                    "scope_removed": scope_removed,
                    "remaining": remaining,
                    "closed_count": facts["doneTickets"],
                    "burned_minutes": facts["burnedMinutes"],
                    "capacity_minutes": capacity,
                    "version": max(previous_versions, default=0) + 1,
                    "closure_version": sprint["closure_version"],
                    "as_of": business_now.isoformat(),
                    "freshness": "LOCAL_CLOSURE",
                    **(
                        {"ticket_outcomes": _closed_ticket_outcomes(rows)}
                        if unit == "TICKETS"
                        else {}
                    ),
                }
            )
        tables["audit_events"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "actor_id": actor["employeeId"],
                "action": "SPRINT_CLOSED",
                "entity_type": "sprint",
                "entity_id": sprint_id,
                "before": {"state": prior_state},
                "after": {"state": "CLOSED", "unresolved": unresolved},
                "occurred_at": business_now.isoformat(),
                "correlation_id": str(uuid4()),
                "reason": reason or "No tickets carried over",
            }
        )
        return {
            "sprint": sprint,
            "facts": sprint_facts(tables, sprint),
            "unresolvedTicketIds": unresolved,
        }


def _closed_ticket_outcomes(rows: list[tuple[dict, dict, dict]]) -> list[dict]:
    return [
        {
            "membership_id": member["id"],
            "ticket_id": ticket["id"],
            "outcome": member["outcome"],
            "spillover_reason": member.get("spillover_reason"),
        }
        for member, _, ticket in rows
    ]


def reopen_sprint(
    store, actor: dict, sprint_id: str, expected_version: int, reason: str, business_now: datetime
) -> dict:
    if len(reason.strip()) < 5:
        raise HTTPException(422, "A correction reason is required")
    with store.transaction() as tables:
        sprint = find(tables["sprints"], sprint_id)
        if not sprint or sprint["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Sprint not found")
        require_project(tables, actor, sprint["project_id"], manage=True)
        if sprint["state"] != "CLOSED":
            raise HTTPException(409, "Only a closed sprint can be reopened")
        if sprint["version"] != expected_version:
            raise HTTPException(409, "Sprint version conflict")
        if any(
            other["id"] != sprint_id
            and other["project_id"] == sprint["project_id"]
            and other["state"] in {"PLANNED", "ACTIVE", "ENDED_AWAITING_CLOSURE"}
            and other["start_date"] <= sprint["end_date"]
            and other["end_date"] >= sprint["start_date"]
            for other in tables["sprints"]
        ):
            raise HTTPException(409, "Another open sprint overlaps these dates")
        prior_closure = sprint["closure_version"]
        # Older closures only stored per-ticket decisions on their membership rows.
        rows = sprint_rows(tables, sprint_id)
        prior_decision = {
            "state": "CLOSED",
            "closure_version": prior_closure,
            "closed_at": sprint.get("closed_at"),
            "closed_by": sprint.get("closed_by"),
            "ticket_outcomes": _closed_ticket_outcomes(rows),
        }
        sprint["state"] = "ACTIVE"
        sprint["closed_at"] = None
        sprint["closed_by"] = None
        sprint["version"] += 1
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "SPRINT_REOPENED",
            "sprint",
            sprint_id,
            before=prior_decision,
            after={"state": "ACTIVE", "version": sprint["version"], "reason": reason.strip()},
            occurred_at=business_now,
        )
        return sprint
