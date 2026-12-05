"""Burndown worksheet rules that mirror the team's sprint spreadsheet.

Sprint header (days): Working Days, Holidays, Others, Ticket Estimation & Finalization,
Release, PR and Training. Sprint Dev Days = Working Days - Holidays - planned activities.

Per member: available hours = ROUND((Dev Days - planned leave - unplanned leave)
* hours per day * bandwidth). The team total is the starting point of the ideal burndown.
"""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated
from uuid import UUID

from fastapi import HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .relational_work import Version, audit, project_scope, required, router, row, rows, secured

ACTIVITIES = {
    "others": "Others",
    "estimation": "Ticket Estimation & Finalization",
    "release": "Release",
    "pr": "PR",
    "training": "Training",
}
CATEGORIES = ("Admin", "BE", "Dash", "Design", "FE", "Test", "CLI", "Others")
PREFIXES = {"T": "Test", "TEST": "Test", "AUTOMATION": "Test", "DASHBOARD": "Dash"}
DROPPED = {"Dropped", "Hold", "Invalid"}
FINISHED = {"done", "cancelled"}
Days = Annotated[float, Field(ge=0, le=367)]


def _half_up(value) -> int:
    return int(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def calendar_defaults(schedule: dict, weekdays, day_minutes: int) -> dict:
    """Working days are calendar weekdays; holidays are weekdays without scheduled time."""
    weekday_dates = [day for day in schedule if date.fromisoformat(day).isoweekday() in weekdays]
    holidays = sum(schedule[day] == 0 for day in weekday_dates)
    return {"working_days": len(weekday_dates), "holidays": holidays, "day_minutes": day_minutes}


def sheet_config(rules: dict, defaults: dict) -> dict:
    activity = rules.get("activity_days") or {}
    activities = {key: float(activity.get(key, 0) or 0) for key in ACTIVITIES}
    working = float(rules.get("working_days", defaults["working_days"]))
    holidays = float(rules.get("holidays", defaults["holidays"]))
    return {
        "working_days": working,
        "holidays": holidays,
        "activity_days": activities,
        "dev_days": max(0.0, working - holidays - sum(activities.values())),
        "day_minutes": defaults["day_minutes"],
        "defaults": {k: defaults[k] for k in ("working_days", "holidays")},
    }


def available_minutes(config: dict, bandwidth_percent, planned_days, unplanned_days) -> int:
    days = max(0.0, config["dev_days"] - planned_days - unplanned_days)
    hours = days * config["day_minutes"] / 60 * bandwidth_percent / 100
    return _half_up(hours) * 60


def member_rows(
    config: dict, capacity: list, plans: dict, items: list, managers: frozenset = frozenset()
) -> list:
    """Combine the roster, stored edits, approved leave and ticket effort per member.

    Project managers count towards team hours only when they own sprint tickets, unless a
    manager sets their bandwidth explicitly.
    """
    day_minutes = config["day_minutes"] or 480
    effort = owner_effort(items)
    result = []
    for member in capacity:
        user = str(member["user_id"])
        plan = plans.get(user, {})
        derived_planned = member.get("planned_leave_minutes", 0) / day_minutes
        derived_unplanned = member.get("unplanned_leave_minutes", 0) / day_minutes

        def pick(key, fallback, plan=plan):
            value = plan.get(key)
            return float(value) if value is not None else fallback

        working = user in effort or user not in managers
        bandwidth = pick("bandwidth_percent", 100.0 if working else 0.0)
        planned = pick("planned_leave_days", round(derived_planned, 2))
        unplanned = pick("unplanned_leave_days", round(derived_unplanned, 2))
        totals = effort.get(user, {"estimated_minutes": 0, "burned_minutes": 0})
        result.append(
            {
                "user_id": member["user_id"],
                "display_name": member["display_name"],
                "bandwidth_percent": bandwidth,
                "planned_leave_days": planned,
                "unplanned_leave_days": unplanned,
                "leave_source": "sheet"
                if plan.get("planned_leave_days") is not None
                or plan.get("unplanned_leave_days") is not None
                else "approved_leave",
                "plan_version": plan.get("version"),
                "available_minutes": available_minutes(config, bandwidth, planned, unplanned),
                "estimated_minutes": totals["estimated_minutes"],
                "burned_minutes": totals["burned_minutes"],
            }
        )
    return result


def owner_effort(items: list) -> dict:
    totals = {}
    for row_ in ticket_rows(items):
        if not row_["user_id"]:
            continue
        values = totals.setdefault(
            str(row_["user_id"]), {"estimated_minutes": 0, "burned_minutes": 0}
        )
        values["estimated_minutes"] += row_["estimated_minutes"] or 0
        values["burned_minutes"] += row_["burned_minutes"] or 0
    return totals


def ticket_category(item: dict) -> str:
    labels = {label.casefold(): label for label in item.get("github_labels") or []}
    for category in CATEGORIES:
        if category.casefold() in labels:
            return category
    prefix = re.match(r"\s*([A-Za-z]+)\s*:", item.get("title") or "")
    if prefix:
        word = prefix.group(1).upper()
        named = next((c for c in CATEGORIES if c.upper() == word), None)
        if named or word in PREFIXES:
            return named or PREFIXES[word]
    named = item.get("category")
    return named if named in CATEGORIES else "Others"


def sheet_status(item: dict, ended: bool) -> str:
    labels = {label.casefold() for label in item.get("github_labels") or []}
    if "invalid" in labels:
        return "Invalid"
    if labels & {"hold", "on hold", "on-hold"}:
        return "Hold"
    if item["status"] == "cancelled" or "dropped" in labels:
        return "Dropped"
    if item["status"] == "done":
        return "Done"
    if ended:
        return "Spill-Over"
    return {"blocked": "Blocked", "in_progress": "In progress"}.get(item["status"], "Open")


def ticket_rows(items: list, names: dict | None = None, ended: bool = False) -> list:
    """One row per owner, as in the spreadsheet; multi-assignee issues span several rows."""
    names = names or {}
    result = []
    for item in items:
        if not item.get("included", True):
            continue
        base = {
            "item_id": item["item_id"],
            "title": item["title"],
            "category": ticket_category(item),
            "status": sheet_status(item, ended),
            "github_issue_number": item.get("github_issue_number"),
            "github_repository": item.get("github_repository"),
        }
        if item.get("github_effort"):
            owners = [
                {
                    "user_id": person.get("user_id"),
                    "owner": names.get(str(person.get("user_id")))
                    or person.get("login")
                    or person.get("label")
                    or "Unmatched",
                    "estimated_minutes": person["estimated_minutes"],
                    "burned_minutes": person["burned_minutes"],
                }
                for person in item["github_effort"]
            ]
        else:
            assignees = list(
                dict.fromkeys(
                    map(str, (item.get("assignee_ids") or []) + item.get("github_owner_ids", []))
                )
            )
            burned = item.get("actual_by_user") or {}
            owners = [
                {
                    "user_id": user,
                    "owner": names.get(user, user),
                    "estimated_minutes": item.get("current_estimate_minutes") if index == 0 else 0,
                    "burned_minutes": burned.get(user, 0),
                }
                for index, user in enumerate(assignees)
            ] or [
                {
                    "user_id": None,
                    "owner": "Unassigned",
                    "estimated_minutes": item.get("current_estimate_minutes"),
                    "burned_minutes": item.get("actual_minutes") or 0,
                }
            ]
        for index, owner in enumerate(owners):
            result.append(base | owner | {"first_row": index == 0})
    return result


def category_summary(rows_: list) -> list:
    """Per-category Total, Closed, Spilled over, Dropped/Hold, hours and closure rate."""
    columns = {
        category: {
            "category": category,
            "total": 0,
            "closed": 0,
            "spilled_over": 0,
            "dropped_hold": 0,
            "burned_minutes": 0,
            "estimated_minutes": 0,
        }
        for category in CATEGORIES
    }
    for line in rows_:
        values = columns[line["category"]]
        values["burned_minutes"] += line["burned_minutes"] or 0
        values["estimated_minutes"] += line["estimated_minutes"] or 0
        if not line["first_row"]:
            continue
        values["total"] += 1
        values["closed"] += line["status"] == "Done"
        values["dropped_hold"] += line["status"] in DROPPED
    total = {"category": "Total"} | {
        key: sum(v[key] for v in columns.values())
        for key in next(iter(columns.values()))
        if key != "category"
    }
    result = [*columns.values(), total]
    for values in result:
        values["spilled_over"] = values["total"] - values["closed"] - values["dropped_hold"]
        values["closed_percent"] = (
            round(values["closed"] * 100 / values["total"], 1) if values["total"] else None
        )
    return result


def ideal_series(schedule: dict, total_minutes: int) -> dict:
    """Ideal remaining hours at the end of each day, falling evenly over working days."""
    working = [day for day, minutes in schedule.items() if minutes > 0]
    remaining = {}
    done = 0
    for day in schedule:
        done += day in working
        remaining[day] = (
            round(total_minutes * (len(working) - done) / len(working)) if working else None
        )
    return remaining


# ---------------------------------------------------------------- persistence and routes


def load_plans(conn, sprint_id) -> dict:
    return {
        str(v["user_id"]): v
        for v in rows(
            conn, "SELECT * FROM work.sprint_member_plans WHERE sprint_id=%s", (sprint_id,)
        )
    }


def defaults_for(conn, project, sprint, schedule) -> dict:
    from .relational_capacity import DEFAULT, calendar_data, rules_for

    rules = rules_for(calendar_data(conn, project), sprint["start_date"])
    weekdays = rules["weekdays"] if isinstance(rules["weekdays"], list) else DEFAULT["weekdays"]
    minutes = rules["daily_minutes"] if isinstance(rules["daily_minutes"], int) else 480
    return calendar_defaults(schedule, weekdays, minutes or 480)


def build_sheet(conn, sprint, project, schedule, capacity, items) -> dict:
    config = sheet_config(sprint["capacity_rules"], defaults_for(conn, project, sprint, schedule))
    managers = frozenset(
        str(v["user_id"])
        for v in rows(
            conn,
            """SELECT user_id FROM people.memberships WHERE project_id=%s AND role='manager'
            AND valid_from < (%s::date + 1) AND (valid_to IS NULL OR valid_to > %s::date)""",
            (project["id"], sprint["end_date"], sprint["start_date"]),
        )
    )
    members = member_rows(config, capacity, load_plans(conn, sprint["id"]), items, managers)
    return {
        "config": config,
        "members": members,
        "available_minutes": sum(v["available_minutes"] for v in members),
    }


def local_today(conn, project):
    return row(conn, "SELECT (now() AT TIME ZONE %s)::date AS day", (project["timezone"],))["day"]


def header_editable(conn, sprint, project) -> bool:
    """Admins and managers set the header while planning and on the sprint's first day."""
    return sprint["state"] == "planned" or (
        sprint["state"] == "active" and local_today(conn, project) <= sprint["start_date"]
    )


class SheetConfiguration(BaseModel):
    version: Version
    working_days: Days | None = None
    holidays: Days | None = None
    activity_days: dict[str, Days] = Field(default_factory=dict)


class MemberPlan(BaseModel):
    version: int | None = Field(default=None, ge=1)
    bandwidth_percent: float | None = Field(default=None, ge=0, le=100)
    planned_leave_days: Days | None = None
    unplanned_leave_days: Days | None = None


@router.put("/sprints/{sprint_id}/sheet-configuration")
def configure_sheet(sprint_id: UUID, payload: SheetConfiguration, request: Request):
    return secured(
        request,
        "project.manage",
        lambda conn, actor: apply_sheet_configuration(conn, actor, sprint_id, payload),
    )


def apply_sheet_configuration(conn, actor, sprint_id, payload):
    from .relational_sprint_operations import get_sprint

    sprint, project = get_sprint(conn, actor, sprint_id, True)
    if sprint["version"] != payload.version:
        raise HTTPException(409, "Sprint version changed")
    if not header_editable(conn, sprint, project):
        raise HTTPException(409, "The sprint header can be changed until the sprint's first day")
    if set(payload.activity_days) - set(ACTIVITIES):
        raise HTTPException(422, "Unknown planned activity")
    rules = {
        k: v for k, v in sprint["capacity_rules"].items() if k not in {"working_days", "holidays"}
    }
    rules["activity_days"] = payload.activity_days
    for key in ("working_days", "holidays"):
        if getattr(payload, key) is not None:
            rules[key] = getattr(payload, key)
    from .relational_capacity import schedule

    calendar = schedule(conn, project, sprint["start_date"], sprint["end_date"])
    config = sheet_config(rules, defaults_for(conn, project, sprint, calendar))
    if config["working_days"] - config["holidays"] - sum(config["activity_days"].values()) < 0:
        raise HTTPException(422, "Holidays and planned activities exceed the working days")
    updated = row(
        conn,
        """UPDATE work.sprints SET capacity_rules=%s,updated_at=now(),version=version+1
        WHERE id=%s RETURNING *""",
        (Jsonb(rules), sprint_id),
    )
    audit(conn, actor, "sprint", "sheet_configured", updated, sprint)
    return updated


@router.put("/sprints/{sprint_id}/member-plans/{user_id}")
def save_member_plan(sprint_id: UUID, user_id: UUID, payload: MemberPlan, request: Request):
    """Members edit their own leave; managers and admins edit leave and bandwidth for anyone."""
    return secured(
        request,
        "work.write",
        lambda conn, actor: apply_member_plan(conn, actor, sprint_id, user_id, payload),
    )


def apply_member_plan(conn, actor, sprint_id, user_id, payload):
    from .relational_sprint_operations import manages_project

    sprint = required(
        row(conn, "SELECT * FROM work.sprints WHERE id=%s FOR UPDATE", (sprint_id,)), "Sprint"
    )
    project_scope(conn, actor, sprint["project_id"])
    manager = manages_project(conn, actor, sprint["project_id"])
    changes = payload.model_fields_set - {"version"}
    if not changes:
        raise HTTPException(422, "Change bandwidth or leave")
    if not manager and (user_id != actor.user_id or "bandwidth_percent" in changes):
        raise HTTPException(403, "Only managers can change bandwidth or other members' leave")
    if sprint["state"] == "closed":
        raise HTTPException(409, "Closed sprints are read-only")
    if not row(
        conn,
        """SELECT 1 FROM people.memberships WHERE project_id=%s AND user_id=%s
        AND valid_from < (%s::date + 1) AND (valid_to IS NULL OR valid_to > %s::date)""",
        (sprint["project_id"], user_id, sprint["end_date"], sprint["start_date"]),
    ):
        raise HTTPException(422, "Choose a member of this sprint's project")
    current = row(
        conn,
        "SELECT * FROM work.sprint_member_plans WHERE sprint_id=%s AND user_id=%s FOR UPDATE",
        (sprint_id, user_id),
    )
    if current and payload.version != current["version"]:
        raise HTTPException(409, "This member's plan changed")
    values = {key: getattr(payload, key) for key in changes}
    if current:
        assignments = ",".join(f"{key}=%s" for key in values)
        updated = row(
            conn,
            f"""UPDATE work.sprint_member_plans SET {assignments},updated_by=%s,updated_at=now(),
            version=version+1 WHERE id=%s RETURNING *""",
            (*values.values(), actor.user_id, current["id"]),
        )
    else:
        columns = ",".join(values)
        updated = row(
            conn,
            f"""INSERT INTO work.sprint_member_plans (sprint_id,user_id,updated_by,{columns})
            VALUES (%s,%s,%s,{",".join(["%s"] * len(values))}) RETURNING *""",
            (sprint_id, user_id, actor.user_id, *values.values()),
        )
    audit(conn, actor, "sprint_member_plan", "updated", updated, current)
    return updated
