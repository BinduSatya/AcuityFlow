"""Versioned business calendars and sprint capacity calculations."""

from datetime import date, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .relational_work import project_scope, router, row, rows, secured

DayMinutes = Annotated[int, Field(ge=0, le=1440)]
Weekday = Annotated[int, Field(ge=1, le=7)]
DEFAULT = {"weekdays": [1, 2, 3, 4, 5], "daily_minutes": 480, "holidays": [], "overrides": {}}


class CalendarRevision(BaseModel):
    effective_date: date
    weekdays: set[Weekday] = Field(min_length=1)
    daily_minutes: DayMinutes
    holidays: list[date] = Field(default_factory=list, max_length=366)
    overrides: dict[date, DayMinutes] = Field(default_factory=dict, max_length=366)


def days(start, end):
    return (start + timedelta(days=i) for i in range((end - start).days + 1))


def calendar_data(conn, project):
    linked = None
    if project["calendar_id"]:
        linked = row(
            conn,
            "SELECT config FROM ops.settings WHERE id=%s AND kind='calendar'",
            (project["calendar_id"],),
        )
        if not linked:
            raise HTTPException(422, "The project calendar is invalid")
    versions = rows(
        conn,
        """
        SELECT setting_key,config FROM ops.settings WHERE kind='calendar' AND state='active'
          AND setting_key IN ('sprint-calendar:company',%s)
        ORDER BY config->>'effective_date' DESC,revision DESC
    """,
        (f"sprint-calendar:{project['id']}",),
    )
    company = rows(
        conn,
        """SELECT config FROM ops.settings WHERE kind='company' AND state='active'
           AND organisation_id=%s AND setting_key=%s
           ORDER BY config->>'effective_date' DESC,revision DESC""",
        (project["organisation_id"], f"defaults:{project['organisation_id']}"),
    )
    versions.extend(
        {
            "setting_key": "company-settings",
            "config": {
                "effective_date": entry["config"]["effective_date"],
                "weekdays": entry["config"]["weekdays"],
                "daily_minutes": entry["config"]["working_minutes_per_day"],
            },
        }
        for entry in company
    )
    return linked["config"] if linked else {}, versions


def rules_for(calendar, day):
    linked, versions = calendar
    effective = {}
    for version in versions:
        if version["config"]["effective_date"] <= day.isoformat():
            effective.setdefault(version["setting_key"], version["config"])
    company_defaults = effective.pop("company-settings", {})
    company = effective.pop("sprint-calendar:company", {})
    project = next(iter(effective.values()), {})
    return DEFAULT | company_defaults | company | linked | project


def schedule(conn, project, start, end):
    calendar = calendar_data(conn, project)
    result = {}
    for day in days(start, end):
        key = day.isoformat()
        rules = rules_for(calendar, day)
        weekdays = rules["weekdays"] if isinstance(rules["weekdays"], list) else DEFAULT["weekdays"]
        holidays = rules["holidays"] if isinstance(rules["holidays"], list) else []
        overrides = rules["overrides"] if isinstance(rules["overrides"], dict) else {}
        normal = rules["daily_minutes"] if isinstance(rules["daily_minutes"], int) else 480
        result[key] = overrides.get(
            key, normal if day.isoweekday() in weekdays and key not in holidays else 0
        )
    return result


def validate_dates(conn, project, start, end):
    if end < start or (end - start).days > 366:
        raise HTTPException(422, "Provide an ordered sprint date range of at most 367 days")
    if any(calendar_data(conn, project)) and not any(schedule(conn, project, start, end).values()):
        raise HTTPException(422, "Sprint must contain working time on its project calendar")


def capacity(conn, project, sprint, calendar):
    roster = rows(
        conn,
        """
        SELECT DISTINCT m.user_id,u.display_name,g.day::date AS business_date
        FROM people.memberships m JOIN people.users u ON u.id=m.user_id
        CROSS JOIN LATERAL generate_series(%s::date::timestamp,%s::date::timestamp,interval '1 day') g(day)
        WHERE m.project_id=%s
          AND m.valid_from < ((g.day + interval '1 day') AT TIME ZONE %s)
          AND (m.valid_to IS NULL OR m.valid_to > (g.day AT TIME ZONE %s))
    """,
        (
            sprint["start_date"],
            sprint["end_date"],
            project["id"],
            project["timezone"],
            project["timezone"],
        ),
    )
    effort = rows(
        conn,
        """
        SELECT user_id,business_date,kind,sum(minutes) AS minutes FROM work.work_entries e
        WHERE state='approved' AND business_date BETWEEN %s AND %s AND (
            (kind='leave' AND (project_id=%s OR project_id IS NULL))
            OR (kind IN ('worklog','allocation') AND project_id=%s AND (sprint_id=%s OR (sprint_id IS NULL
                AND NOT EXISTS (SELECT FROM work.sprints other WHERE other.project_id=e.project_id
                    AND other.id<>%s AND e.business_date BETWEEN other.start_date AND other.end_date)))))
        GROUP BY user_id,business_date,kind
    """,
        (
            sprint["start_date"],
            sprint["end_date"],
            project["id"],
            project["id"],
            sprint["id"],
            sprint["id"],
        ),
    )
    leave_types = rows(conn, """
        SELECT user_id,business_date,coalesce(details->>'leave_kind','planned') AS leave_kind,
               sum(minutes) AS minutes FROM work.work_entries
        WHERE kind='leave' AND state='approved' AND business_date BETWEEN %s AND %s
          AND (project_id=%s OR project_id IS NULL)
        GROUP BY user_id,business_date,coalesce(details->>'leave_kind','planned')
    """,(sprint["start_date"],sprint["end_date"],project["id"]))
    unplanned = {(e["user_id"],e["business_date"]):e["minutes"] for e in leave_types if e["leave_kind"]=="unplanned"}
    totals = {(e["user_id"], e["business_date"], e["kind"]): e["minutes"] for e in effort}
    members = {}
    for member in roster:
        user, day = member["user_id"], member["business_date"]
        result = members.setdefault(
            user,
            {
                "user_id": user,
                "display_name": member["display_name"],
                "scheduled_minutes": 0,
                "leave_minutes": 0,
                "planned_leave_minutes": 0,
                "unplanned_leave_minutes": 0,
                "allocated_minutes": 0,
                "available_minutes": 0,
                "logged_minutes": 0,
                "available_by_date": {},
            },
        )
        nominal = calendar[day.isoformat()]
        leave = min(nominal, totals.get((user, day, "leave"), 0))
        allocated = totals.get((user, day, "allocation"), 0)
        result["scheduled_minutes"] += nominal
        result["leave_minutes"] += leave
        unexpected = min(leave,unplanned.get((user,day),0))
        result["unplanned_leave_minutes"] += unexpected
        result["planned_leave_minutes"] += leave-unexpected
        result["allocated_minutes"] += allocated
        available = max(0, nominal - leave - allocated)
        result["available_minutes"] += available
        result["available_by_date"][day.isoformat()] = available
        result["logged_minutes"] += totals.get((user, day, "worklog"), 0)
    for result in members.values():
        available = result["available_minutes"]
        result["utilization_percent"] = (
            round(result["logged_minutes"] * 100 / available, 1) if available else None
        )
    return sorted(members.values(), key=lambda member: (member["display_name"], member["user_id"]))


def save_revision(conn, actor, key, payload):
    revision = row(
        conn,
        """
        SELECT coalesce(max(revision),0)+1 AS number FROM ops.settings WHERE kind='calendar' AND setting_key=%s
    """,
        (key,),
    )["number"]
    return row(
        conn,
        """
        INSERT INTO ops.settings (kind,setting_key,revision,state,config,owner_id)
        VALUES ('calendar',%s,%s,'active',%s,%s) RETURNING *
    """,
        (key, revision, Jsonb(payload.model_dump(mode="json")), actor.user_id),
    )


@router.get("/projects/{project_id}/work-calendar")
def get_calendar(project_id: UUID, request: Request, business_date: date | None = None):
    def load(conn, actor):
        project = project_scope(conn, actor, project_id)
        day = (
            business_date
            or row(conn, "SELECT (now() AT TIME ZONE %s)::date AS day", (project["timezone"],))[
                "day"
            ]
        )
        return rules_for(calendar_data(conn, project), day)

    return secured(request, "work.read", load)


@router.post("/projects/{project_id}/work-calendar", status_code=201)
def project_calendar(project_id: UUID, payload: CalendarRevision, request: Request):
    def save(conn, actor):
        project_scope(conn, actor, project_id, manage=True)
        return save_revision(conn, actor, f"sprint-calendar:{project_id}", payload)

    return secured(request, "project.manage", save)


@router.post("/work-calendar", status_code=201)
def company_calendar(payload: CalendarRevision, request: Request):
    return secured(
        request,
        "project.manage",
        lambda conn, actor: save_revision(conn, actor, "sprint-calendar:company", payload),
        role="ADMIN",
    )


@router.get("/work-calendar")
def get_company_calendar(request: Request):
    def load(conn, _):
        current = row(
            conn,
            """
            SELECT config FROM ops.settings WHERE kind='calendar' AND state='active'
              AND setting_key='sprint-calendar:company'
              AND config->>'effective_date'<=current_date::text
            ORDER BY config->>'effective_date' DESC,revision DESC LIMIT 1
        """,
        )
        return DEFAULT | (current["config"] if current else {})

    return secured(request, "project.manage", load, role="ADMIN")
