"""Single-process development scheduler for local jobs and sprint snapshots."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .config import Settings
from .jobs_service import run_job
from .legacy_daily_delivery import deliver_daily_emails
from .services import active_project_grant, find
from .sprint_snapshots_service import capture_snapshot


def _scheduler_actor(tables: dict, project: dict) -> dict | None:
    organisation_id = project["organisation_id"]
    candidates = [
        row
        for row in tables["memberships"]
        if row["organisation_id"] == organisation_id
        and row["status"] == "ACTIVE"
        and row["role"] == "ADMIN"
    ]
    if not candidates:
        managers = {
            row["employee_id"]
            for row in tables["project_memberships"]
            if row["project_id"] == project["id"]
            and row["project_role"] == "MANAGER"
            and active_project_grant(row)
        }
        candidates = [
            row
            for row in tables["memberships"]
            if row["organisation_id"] == organisation_id
            and row["status"] == "ACTIVE"
            and row["employee_id"] in managers
        ]
    for candidate in candidates:
        employee = find(tables["employees"], candidate["employee_id"])
        if employee and employee["status"] == "ACTIVE":
            return {
                "organisationId": organisation_id,
                "employeeId": candidate["employee_id"],
                "role": candidate["role"],
            }
    return None


def _working_day(tables: dict, project: dict, local_date: date) -> bool:
    policy = find(tables["project_policy_versions"], project.get("policy_version_id"))
    calendar = find(tables["work_calendars"], policy.get("calendar_id")) if policy else None
    if not calendar:
        return local_date.isoweekday() <= 5
    return local_date.isoweekday() in calendar["weekday_mask"] and not any(
        holiday["calendar_id"] == calendar["id"] and holiday["date"] == local_date.isoformat()
        for holiday in tables["holidays"]
    )


def run_due(
    store,
    business_now: datetime,
    organisation_id: str | None = None,
    *,
    settings: Settings | None = None,
) -> dict:
    tables = store.snapshot()["tables"]
    policies = sorted(
        (
            row
            for row in tables["notification_policies"]
            if row["event_type"] in {"DAILY_CHECKIN", "DAILY_REPORT"}
            and (organisation_id is None or row["organisation_id"] == organisation_id)
        ),
        key=lambda row: (row["event_type"] != "DAILY_CHECKIN", row["project_id"]),
    )
    executed = []
    skipped = []
    for policy in policies:
        project = find(tables["projects"], policy["project_id"])
        if not project or project["status"] != "ACTIVE":
            continue
        local = business_now.astimezone(ZoneInfo(policy["timezone"]))
        project_date = business_now.astimezone(ZoneInfo(project["timezone"])).date()
        if (
            not _working_day(tables, project, project_date)
            or local.strftime("%H:%M") < policy["schedule"]
        ):
            continue
        actor = _scheduler_actor(tables, project)
        if not actor:
            skipped.append({"projectId": project["id"], "reason": "No active project manager"})
            continue
        try:
            result = run_job(
                store,
                actor,
                project["id"],
                policy["event_type"],
                project_date,
                business_now,
                settings=settings,
            )
            executed.append({"projectId": project["id"], "type": policy["event_type"], **result})
            if policy["event_type"] == "DAILY_CHECKIN":
                for sprint in tables["sprints"]:
                    if sprint["project_id"] == project["id"] and sprint["state"] == "ACTIVE":
                        capture_snapshot(store, actor, sprint["id"], business_now)
        except HTTPException as exc:
            skipped.append(
                {
                    "projectId": project["id"],
                    "type": policy["event_type"],
                    "reason": str(exc.detail),
                }
            )
    if settings:
        deliver_daily_emails(store, settings, organisation_id)
    return {"executed": executed, "skipped": skipped}
