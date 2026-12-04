from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .audit_service import append_audit
from .delivery import active_worklogs, calculate_capacity
from .services import find, require_project
from .sprint_service import sprint_rows


def _days(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def capture_snapshot(store, actor: dict, sprint_id: str, business_now: datetime) -> dict:
    with store.transaction() as tables:
        sprint = find(tables["sprints"], sprint_id)
        if not sprint or sprint["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Sprint not found")
        project = require_project(tables, actor, sprint["project_id"], manage=True)
        if sprint["state"] not in {"ACTIVE", "ENDED_AWAITING_CLOSURE"}:
            raise HTTPException(409, "Sprint is not open for a daily snapshot")
        local_date = business_now.astimezone(ZoneInfo(project["timezone"])).date()
        if local_date < date.fromisoformat(sprint["start_date"]):
            raise HTTPException(409, "Sprint has not started on the project calendar")
        rows = sprint_rows(tables, sprint_id)
        baseline = {
            unit: next(
                (
                    snapshot["baseline"]
                    for snapshot in tables["sprint_daily_snapshots"]
                    if snapshot["sprint_id"] == sprint_id and snapshot["unit"] == unit
                ),
                0,
            )
            for unit in ("TICKETS", "HOURS")
        }
        added_rows = [
            member for member, _, _ in rows if member.get("baseline_estimate_minutes") is None
        ]
        removed_rows = [
            row
            for row in tables["sprint_tickets"]
            if row["sprint_id"] == sprint_id and row.get("removed_at") is not None
        ]
        done = sum(ticket["canonical_status"] == "DONE" for _, _, ticket in rows)
        remaining_minutes = sum(
            0
            if ticket["canonical_status"] == "DONE"
            else max(0, member.get("remaining_minutes") or 0)
            for member, _, ticket in rows
        )
        burned = sum(
            row["minutes"]
            for row in active_worklogs(tables)
            if row.get("sprint_id") == sprint_id and row["work_date"] <= local_date.isoformat()
        )
        capacity = sum(
            calculate_capacity(tables, row)["availableMinutes"]
            for row in tables["sprint_capacity"]
            if row["sprint_id"] == sprint_id
        )
        ticket_ids = {ticket["id"] for _, _, ticket in rows}
        source_event_ids = sorted(
            row["id"]
            for row in tables["ticket_events"]
            if row["ticket_id"] in ticket_ids
            and datetime.fromisoformat(row["occurred_at"])
            .astimezone(ZoneInfo(project["timezone"]))
            .date()
            == local_date
        )
        results = []
        created = 0
        for unit in ("TICKETS", "HOURS"):
            fields = {
                "baseline": baseline[unit],
                "scope_added": len(added_rows)
                if unit == "TICKETS"
                else sum(row["current_estimate_minutes"] or 0 for row in added_rows),
                "scope_removed": len(removed_rows)
                if unit == "TICKETS"
                else sum(row["current_estimate_minutes"] or 0 for row in removed_rows),
                "remaining": len(rows) - done if unit == "TICKETS" else remaining_minutes,
                "closed_count": done,
                "burned_minutes": burned,
                "capacity_minutes": capacity,
                "source_event_ids": source_event_ids,
            }
            prior = [
                row
                for row in tables["sprint_daily_snapshots"]
                if row["sprint_id"] == sprint_id
                and row["unit"] == unit
                and row["local_date"] == local_date.isoformat()
            ]
            latest = max(prior, key=lambda row: row["version"], default=None)
            if (
                latest
                and latest["freshness"] == "LOCAL_RUN_NOW"
                and all(latest.get(key) == value for key, value in fields.items())
            ):
                results.append(latest)
                continue
            snapshot = {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "sprint_id": sprint_id,
                "employee_id": None,
                "local_date": local_date.isoformat(),
                "unit": unit,
                **fields,
                "version": (latest["version"] if latest else 0) + 1,
                "as_of": business_now.isoformat(),
                "freshness": "LOCAL_RUN_NOW",
            }
            tables["sprint_daily_snapshots"].append(snapshot)
            results.append(snapshot)
            created += 1
        if created:
            append_audit(
                tables,
                actor["organisationId"],
                actor["employeeId"],
                "SPRINT_SNAPSHOT_CAPTURED",
                "sprint",
                sprint_id,
                after={"local_date": local_date.isoformat(), "version": results[0]["version"]},
                occurred_at=business_now,
            )
        return {
            "sprintId": sprint_id,
            "localDate": local_date.isoformat(),
            "created": created,
            "snapshots": results,
        }


def burndown_series(tables: dict, actor: dict, sprint_id: str, unit: str) -> dict:
    if unit not in {"TICKETS", "HOURS"}:
        raise HTTPException(422, "Unsupported burndown unit")
    sprint = find(tables["sprints"], sprint_id)
    if not sprint or sprint["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Sprint not found")
    project = require_project(tables, actor, sprint["project_id"])
    policy = find(tables["project_policy_versions"], project["policy_version_id"])
    calendar = find(tables["work_calendars"], policy["calendar_id"])
    holiday_dates = {
        row["date"] for row in tables["holidays"] if row["calendar_id"] == calendar["id"]
    }
    working_days = [
        day
        for day in _days(
            date.fromisoformat(sprint["start_date"]), date.fromisoformat(sprint["end_date"])
        )
        if day.isoweekday() in calendar["weekday_mask"] and day.isoformat() not in holiday_dates
    ]
    latest_by_day = {}
    for row in tables["sprint_daily_snapshots"]:
        if row["sprint_id"] != sprint_id or row["unit"] != unit or row.get("employee_id"):
            continue
        previous = latest_by_day.get(row["local_date"])
        if not previous or (row["version"], row["as_of"]) > (
            previous["version"],
            previous["as_of"],
        ):
            latest_by_day[row["local_date"]] = row
    points = []
    for day, row in sorted(latest_by_day.items()):
        remaining_days = sum(working_day.isoformat() > day for working_day in working_days)
        ideal = (
            float(Decimal(row["baseline"]) * Decimal(remaining_days) / Decimal(len(working_days)))
            if working_days
            else None
        )
        points.append(
            {
                "localDate": day,
                "baseline": row["baseline"],
                "idealRemaining": ideal,
                "actualRemaining": row["remaining"],
                "scopeAdded": row["scope_added"],
                "scopeRemoved": row["scope_removed"],
                "closedCount": row["closed_count"],
                "burnedMinutes": row["burned_minutes"],
                "capacityMinutes": row["capacity_minutes"],
                "version": row["version"],
                "freshness": row["freshness"],
                "sourceEventIds": row.get("source_event_ids", []),
            }
        )
    return {
        "sprintId": sprint_id,
        "unit": unit,
        "numericUnit": "MINUTES" if unit == "HOURS" else "TICKETS",
        "points": points,
        "forecast": None,
        "forecastReason": "No calibrated historical model is available for this demo.",
    }
