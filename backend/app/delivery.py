from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_FLOOR, Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .audit_service import append_audit
from .evidence_service import record_evidence
from .services import active_project_grant, find, project_ticket, require_project


def days_between(start: date, end: date):
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def calculate_capacity(tables: dict, capacity: dict) -> dict:
    sprint = find(tables["sprints"], capacity["sprint_id"])
    policy = find(tables["project_policy_versions"], capacity["policy_version_id"])
    calendar = find(tables["work_calendars"], policy["calendar_id"])
    start, end = date.fromisoformat(sprint["start_date"]), date.fromisoformat(sprint["end_date"])
    holidays = {
        holiday["date"]
        for holiday in tables["holidays"]
        if holiday["calendar_id"] == calendar["id"]
    }
    working = {
        day.isoformat()
        for day in days_between(start, end)
        if day.isoweekday() in calendar["weekday_mask"] and day.isoformat() not in holidays
    }
    gross = len(working) * calendar["work_minutes_per_day"]
    leave_by_day = {}
    approved = {
        leave["id"]
        for leave in tables["leave_requests"]
        if leave["employee_id"] == capacity["employee_id"]
        and leave["status"] in {"APPROVED", "CANCELLATION_REQUESTED"}
    }
    for leave_day in tables["leave_days"]:
        if leave_day["leave_id"] in approved and leave_day["work_date"] in working:
            leave_by_day[leave_day["work_date"]] = min(
                calendar["work_minutes_per_day"],
                leave_by_day.get(leave_day["work_date"], 0) + leave_day["approved_minutes"],
            )
    leave_minutes = sum(leave_by_day.values())
    overhead = sum(
        row["minutes"]
        for row in tables["capacity_overheads"]
        if row["capacity_id"] == capacity["id"]
    )
    net = max(0, gross - leave_minutes - overhead)
    available = int(
        (Decimal(net) * Decimal(capacity["bandwidth_pct"]) / Decimal(100)).to_integral_value(
            rounding=ROUND_FLOOR
        )
    )
    return {
        "grossMinutes": gross,
        "approvedLeaveMinutes": leave_minutes,
        "overheadMinutes": overhead,
        "bandwidthPct": capacity["bandwidth_pct"],
        "availableMinutes": available,
        "workingDays": len(working),
    }


def set_sprint_capacity(
    store,
    actor: dict,
    sprint_id: str,
    employee_id: str,
    bandwidth_pct: int,
    expected_version: int | None,
    business_now: datetime,
) -> dict:
    if not 0 <= bandwidth_pct <= 100:
        raise HTTPException(422, "Bandwidth must be between 0 and 100 percent")
    with store.transaction() as tables:
        sprint = find(tables["sprints"], sprint_id)
        if not sprint or sprint["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Sprint not found")
        project = require_project(tables, actor, sprint["project_id"], manage=True)
        if sprint["state"] not in {"PLANNED", "ACTIVE", "ENDED_AWAITING_CLOSURE"}:
            raise HTTPException(409, "Sprint capacity is locked")
        if not any(
            row["project_id"] == project["id"]
            and row["employee_id"] == employee_id
            and active_project_grant(row)
            for row in tables["project_memberships"]
        ):
            raise HTTPException(404, "Active project employee not found")
        capacity = next(
            (
                row
                for row in tables["sprint_capacity"]
                if row["sprint_id"] == sprint_id and row["employee_id"] == employee_id
            ),
            None,
        )
        if capacity:
            if expected_version != capacity["version"]:
                raise HTTPException(409, "Capacity version conflict")
            before = {"bandwidth_pct": capacity["bandwidth_pct"]}
            capacity["bandwidth_pct"] = bandwidth_pct
            capacity["version"] += 1
        else:
            if expected_version is not None:
                raise HTTPException(409, "Capacity does not yet exist")
            before = None
            capacity = {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "sprint_id": sprint_id,
                "employee_id": employee_id,
                "bandwidth_pct": bandwidth_pct,
                "available_minutes": 0,
                "version": 1,
                "effective_at": business_now.isoformat(),
                "policy_version_id": project["policy_version_id"],
            }
            tables["sprint_capacity"].append(capacity)
        capacity["available_minutes"] = calculate_capacity(tables, capacity)["availableMinutes"]
        capacity["effective_at"] = business_now.isoformat()
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "SPRINT_CAPACITY_SET",
            "sprint_capacity",
            capacity["id"],
            before=before,
            after={
                "bandwidth_pct": bandwidth_pct,
                "available_minutes": capacity["available_minutes"],
            },
            occurred_at=business_now,
        )
        return {
            "id": capacity["id"],
            "employeeId": employee_id,
            "version": capacity["version"],
            **calculate_capacity(tables, capacity),
        }


def create_leave(
    store, actor: dict, start: date, end: date, partial_minutes: int | None, kind: str
):
    if end < start or (
        partial_minutes is not None and (start != end or not 1 <= partial_minutes <= 480)
    ):
        raise HTTPException(422, "Invalid leave dates or minutes")
    with store.transaction() as tables:
        requested_days = {day.isoformat() for day in days_between(start, end)}
        for leave in tables["leave_requests"]:
            if leave["employee_id"] != actor["employeeId"] or leave["status"] not in {
                "PENDING",
                "APPROVED",
                "CANCELLATION_REQUESTED",
            }:
                continue
            existing = {
                day.isoformat()
                for day in days_between(
                    date.fromisoformat(leave["start_date"]), date.fromisoformat(leave["end_date"])
                )
            }
            if requested_days & existing:
                raise HTTPException(409, "Overlapping leave request")
        row = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "employee_id": actor["employeeId"],
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "partial_minutes": partial_minutes,
            "type": kind,
            "status": "PENDING",
            "approver_id": None,
            "decided_at": None,
            "note": None,
            "version": 1,
        }
        tables["leave_requests"].append(row)
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "LEAVE_REQUESTED",
            "leave",
            row["id"],
            after={
                "start_date": row["start_date"],
                "end_date": row["end_date"],
                "partial_minutes": row["partial_minutes"],
            },
        )
        return row


def can_decide_leave(tables: dict, actor: dict, leave: dict) -> bool:
    if (
        leave["organisation_id"] != actor["organisationId"]
        or leave["employee_id"] == actor["employeeId"]
    ):
        return False
    if actor["role"] == "ADMIN":
        return True
    if actor["role"] != "MANAGER":
        return False
    current = datetime.now(UTC)
    return any(
        assignment["organisation_id"] == actor["organisationId"]
        and assignment["employee_id"] == leave["employee_id"]
        and assignment["manager_employee_id"] == actor["employeeId"]
        and datetime.fromisoformat(assignment["valid_from"]) <= current
        and (
            assignment.get("valid_to") is None
            or current < datetime.fromisoformat(assignment["valid_to"])
        )
        for assignment in tables["manager_assignments"]
    )


def _require_leave_decider(tables: dict, actor: dict, leave: dict) -> None:
    if leave["employee_id"] == actor["employeeId"]:
        raise HTTPException(403, "Self approval denied")
    if not can_decide_leave(tables, actor, leave):
        raise HTTPException(404, "Leave not found")


def _recalculate_leave_capacities(tables: dict, leave: dict) -> None:
    for capacity in tables["sprint_capacity"]:
        if capacity["employee_id"] != leave["employee_id"]:
            continue
        sprint = find(tables["sprints"], capacity["sprint_id"])
        if (
            sprint["state"] == "CLOSED"
            or sprint["end_date"] < leave["start_date"]
            or sprint["start_date"] > leave["end_date"]
        ):
            continue
        capacity["available_minutes"] = calculate_capacity(tables, capacity)["availableMinutes"]
        capacity["version"] += 1
        capacity["effective_at"] = datetime.now(UTC).isoformat()


def decide_leave(store, actor: dict, leave_id: str, decision: str, version: int):
    if decision not in {"APPROVED", "REJECTED"}:
        raise HTTPException(422, "Invalid decision")
    with store.transaction() as tables:
        leave = find(tables["leave_requests"], leave_id)
        if not leave or leave["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Leave not found")
        _require_leave_decider(tables, actor, leave)
        if leave["status"] != "PENDING" or leave["version"] != version:
            raise HTTPException(409, "Leave state or version conflict")
        leave["status"] = decision
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "LEAVE_DECIDED",
            "leave",
            leave_id,
            before={"status": "PENDING"},
            after={"status": decision},
        )
        leave["approver_id"] = actor["employeeId"]
        leave["decided_at"] = datetime.now(UTC).isoformat()
        leave["version"] += 1
        if decision == "APPROVED":
            start, end = (
                date.fromisoformat(leave["start_date"]),
                date.fromisoformat(leave["end_date"]),
            )
            for day in days_between(start, end):
                if day.isoweekday() > 5:
                    continue
                tables["leave_days"].append(
                    {
                        "id": str(uuid4()),
                        "organisation_id": actor["organisationId"],
                        "leave_id": leave_id,
                        "work_date": day.isoformat(),
                        "approved_minutes": leave["partial_minutes"] or 480,
                    }
                )
            _recalculate_leave_capacities(tables, leave)
        return leave


def request_leave_cancellation(store, actor: dict, leave_id: str, version: int) -> dict:
    with store.transaction() as tables:
        leave = find(tables["leave_requests"], leave_id)
        if (
            not leave
            or leave["organisation_id"] != actor["organisationId"]
            or leave["employee_id"] != actor["employeeId"]
        ):
            raise HTTPException(404, "Leave not found")
        if leave["version"] != version or leave["status"] not in {"PENDING", "APPROVED"}:
            raise HTTPException(409, "Leave state or version conflict")
        before = leave["status"]
        leave["status"] = "CANCELLED" if before == "PENDING" else "CANCELLATION_REQUESTED"
        leave["version"] += 1
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "LEAVE_CANCELLATION_REQUESTED",
            "leave",
            leave_id,
            before={"status": before},
            after={"status": leave["status"]},
        )
        return leave


def decide_leave_cancellation(
    store, actor: dict, leave_id: str, version: int, approve: bool
) -> dict:
    with store.transaction() as tables:
        leave = find(tables["leave_requests"], leave_id)
        if not leave or leave["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Leave not found")
        _require_leave_decider(tables, actor, leave)
        if leave["status"] != "CANCELLATION_REQUESTED" or leave["version"] != version:
            raise HTTPException(409, "Leave state or version conflict")
        leave["status"] = "CANCELLED" if approve else "APPROVED"
        leave["version"] += 1
        leave["approver_id"] = actor["employeeId"]
        leave["decided_at"] = datetime.now(UTC).isoformat()
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "LEAVE_CANCELLATION_DECIDED",
            "leave",
            leave_id,
            before={"status": "CANCELLATION_REQUESTED"},
            after={"status": leave["status"]},
        )
        if approve:
            _recalculate_leave_capacities(tables, leave)
        return leave


def active_worklogs(tables: dict) -> list[dict]:
    superseded = {
        row.get("supersedes_id") for row in tables["worklogs"] if row.get("supersedes_id")
    }
    return [row for row in tables["worklogs"] if row["id"] not in superseded]


def _worklog_sprint(tables: dict, project_ticket_id: str, work_date: date) -> dict | None:
    memberships = [
        member
        for member in tables["sprint_tickets"]
        if member["project_ticket_id"] == project_ticket_id and member.get("removed_at") is None
    ]
    return next(
        (
            find(tables["sprints"], member["sprint_id"])
            for member in memberships
            if find(tables["sprints"], member["sprint_id"])["start_date"]
            <= work_date.isoformat()
            <= find(tables["sprints"], member["sprint_id"])["end_date"]
        ),
        None,
    )


def create_worklog(
    store,
    actor: dict,
    ticket_id: str,
    work_date: date,
    minutes: int,
    note: str,
    kind: str = "WORK",
):
    if minutes <= 0 or minutes > 1440:
        raise HTTPException(422, "Invalid work minutes")
    if kind not in {"WORK", "PR"}:
        raise HTTPException(422, "Invalid worklog kind")
    with store.transaction() as tables:
        _, join = project_ticket(tables, actor, ticket_id)
        assignees = {
            a["employee_id"]
            for a in tables["ticket_assignments"]
            if a["project_ticket_id"] == join["id"] and a.get("ended_at") is None
        }
        if actor["role"] != "ADMIN" and actor["employeeId"] not in assignees:
            require_project(tables, actor, join["project_id"], manage=True)
        sprint = _worklog_sprint(tables, join["id"], work_date)
        if sprint and sprint["state"] == "CLOSED":
            raise HTTPException(409, "Closed sprint worklog requires amendment")
        row = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "ticket_id": ticket_id,
            "sprint_id": sprint["id"] if sprint else None,
            "employee_id": actor["employeeId"],
            "work_date": work_date.isoformat(),
            "minutes": minutes,
            "kind": kind,
            "external_worklog_id": None,
            "source": "ACUITYFLOW",
            "note": note,
            "version": 1,
            "supersedes_id": None,
            "approved_by": None,
            "created_by": actor["employeeId"],
        }
        tables["worklogs"].append(row)
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "WORKLOG_CREATED",
            "worklog",
            row["id"],
            after={"ticket_id": ticket_id, "minutes": minutes, "work_date": row["work_date"]},
        )
        record_evidence(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            join["project_id"],
            row["sprint_id"],
            ticket_id,
            "WORKLOG",
            datetime.combine(
                work_date,
                time(12),
                tzinfo=ZoneInfo(find(tables["projects"], join["project_id"])["timezone"]),
            ),
            "worklogs",
            row["id"],
            row["version"],
            f"Recorded {minutes} minutes of work on ticket {ticket_id}; impact is not inferred from time alone.",
            "SELF_REPORTED",
        )
        return row


def update_worklog(
    store,
    actor: dict,
    worklog_id: str,
    expected_version: int,
    changes: dict,
    business_now: datetime,
) -> dict:
    allowed = {"work_date", "minutes", "kind", "note"}
    if not changes or not set(changes) <= allowed:
        raise HTTPException(422, "Invalid worklog changes")
    if "minutes" in changes and (
        not isinstance(changes["minutes"], int) or not 0 < changes["minutes"] <= 1440
    ):
        raise HTTPException(422, "Invalid work minutes")
    if "kind" in changes and changes["kind"] not in {"WORK", "PR"}:
        raise HTTPException(422, "Invalid worklog kind")
    if "note" in changes and not isinstance(changes["note"], str):
        raise HTTPException(422, "Invalid worklog note")

    with store.transaction() as tables:
        current = next((row for row in tables["worklogs"] if row["id"] == worklog_id), None)
        if not current or current["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Worklog not found")
        if current not in active_worklogs(tables):
            raise HTTPException(409, "Worklog revision has been superseded")
        if current["version"] != expected_version:
            raise HTTPException(409, "Worklog version conflict")
        ticket, join = project_ticket(tables, actor, current["ticket_id"])
        if actor["employeeId"] != current["employee_id"] and actor["role"] != "ADMIN":
            require_project(tables, actor, join["project_id"], manage=True)
        old_sprint = find(tables["sprints"], current["sprint_id"]) if current["sprint_id"] else None
        if old_sprint and old_sprint["state"] == "CLOSED":
            raise HTTPException(409, "Closed sprint worklog requires amendment")

        work_date = changes.get("work_date", date.fromisoformat(current["work_date"]))
        if not isinstance(work_date, date):
            raise HTTPException(422, "Invalid work date")
        sprint = _worklog_sprint(tables, join["id"], work_date)
        if sprint and sprint["state"] == "CLOSED":
            raise HTTPException(409, "Closed sprint worklog requires amendment")
        revised = {
            **current,
            **changes,
            "id": str(uuid4()),
            "work_date": work_date.isoformat(),
            "sprint_id": sprint["id"] if sprint else None,
            "version": current["version"] + 1,
            "supersedes_id": current["id"],
            "updated_by": actor["employeeId"],
        }
        tables["worklogs"].append(revised)
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "WORKLOG_UPDATED",
            "worklog",
            revised["id"],
            before={
                "work_date": current["work_date"],
                "minutes": current["minutes"],
                "kind": current["kind"],
            },
            after={
                "work_date": revised["work_date"],
                "minutes": revised["minutes"],
                "kind": revised["kind"],
                "supersedes_id": current["id"],
            },
            occurred_at=business_now,
        )
        occurred_at = datetime.combine(
            work_date,
            time(12),
            tzinfo=ZoneInfo(find(tables["projects"], join["project_id"])["timezone"]),
        )
        record_evidence(
            tables,
            actor["organisationId"],
            current["employee_id"],
            join["project_id"],
            revised["sprint_id"],
            ticket["id"],
            "WORKLOG",
            occurred_at,
            "worklogs",
            revised["id"],
            revised["version"],
            f"Worklog revision records {revised['minutes']} minutes ({revised['kind']}) on ticket {ticket['id']}; impact is not inferred from time alone.",
            "SELF_REPORTED",
        )
        return revised


def worklog_history(store, actor: dict, worklog_id: str) -> list[dict]:
    tables = store.snapshot()["tables"]
    target = next((row for row in tables["worklogs"] if row["id"] == worklog_id), None)
    if not target or target["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Worklog not found")
    _, join = project_ticket(tables, actor, target["ticket_id"])
    if target["employee_id"] != actor["employeeId"] and actor["role"] != "ADMIN":
        require_project(tables, actor, join["project_id"], manage=True)

    ids = {worklog_id}
    while True:
        additions = {
            row["id"]
            for row in tables["worklogs"]
            if row["organisation_id"] == actor["organisationId"]
            and (row.get("supersedes_id") in ids or row["id"] in ids)
        }
        if additions <= ids:
            break
        ids.update(additions)
    return sorted(
        (row for row in tables["worklogs"] if row["id"] in ids),
        key=lambda row: (row["version"], row["id"]),
    )
