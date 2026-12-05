from datetime import date, datetime
from hashlib import sha256
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .analytics import project_dashboard
from .config import Settings
from .daily_mail import checkin_email, incomplete_email, report_email
from .evidence_service import record_evidence
from .legacy_daily_delivery import record_daily_email
from .services import active_project_grant, find, require_project


def project_recipient_roles(tables: dict, project: dict) -> dict[str, str]:
    active = {
        employee["id"]
        for employee in tables["employees"]
        if employee["organisation_id"] == project["organisation_id"]
        and employee["status"] == "ACTIVE"
    }
    return {
        member["employee_id"]: member["project_role"]
        for member in tables["project_memberships"]
        if member["organisation_id"] == project["organisation_id"]
        and member["project_id"] == project["id"]
        and member["employee_id"] in active
        and active_project_grant(member)
    }


def local_notification(
    tables: dict,
    organisation_id: str,
    project_id: str,
    recipient_id: str,
    event_type: str,
    local_date: date,
    content_ref: str,
    timestamp: datetime,
    version: int = 1,
) -> str | None:
    kind = "checkin" if event_type == "DAILY_CHECKIN" else "report"
    key = f"{organisation_id}:{project_id}:{kind}:{local_date.isoformat()}:{recipient_id}"
    if kind == "report":
        key += f":{version}"
    if any(row["logical_key"] == key for row in tables["notifications"]):
        return None
    endpoint = next(
        (
            row
            for row in tables["notification_endpoints"]
            if row["employee_id"] == recipient_id
            and row["channel"] == "IN_APP"
            and row["enabled"]
            and row.get("verified_at")
        ),
        None,
    )
    if not endpoint:
        return None
    policy = next(
        (
            row
            for row in tables["notification_policies"]
            if row["project_id"] == project_id and row["event_type"] == event_type
        ),
        None,
    )
    notification_id = str(uuid4())
    tables["notifications"].append(
        {
            "id": notification_id,
            "organisation_id": organisation_id,
            "recipient_id": recipient_id,
            "policy_id": policy["id"] if policy else None,
            "logical_key": key,
            "content_ref": content_ref,
            "state": "UNREAD",
            "created_at": timestamp.isoformat(),
        }
    )
    tables["delivery_attempts"].append(
        {
            "id": str(uuid4()),
            "organisation_id": organisation_id,
            "notification_id": notification_id,
            "channel": "IN_APP",
            "response_id": None,
            "status": "SIMULATED_DELIVERED",
            "next_retry": None,
        }
    )
    return notification_id


def run_job(
    store,
    actor: dict,
    project_id: str,
    job_type: str,
    local_date: date,
    business_now: datetime,
    *,
    settings: Settings | None = None,
) -> dict:
    if job_type not in {"DAILY_CHECKIN", "DAILY_REPORT"}:
        raise HTTPException(422, "Unsupported job type")
    with store.transaction() as tables:
        project = require_project(tables, actor, project_id, manage=True)
        today = business_now.astimezone(ZoneInfo(project["timezone"])).date()
        if local_date != today:
            raise HTTPException(422, "Demo jobs support the current business date only")
        key = f"{actor['organisationId']}:{project_id}:{job_type}:{local_date.isoformat()}"
        if job_type == "DAILY_REPORT":
            source_versions = sorted(
                f"{row['id']}:{row['version']}:{row['state']}"
                for row in tables["daily_checkins"]
                if row["project_id"] == project_id and row["local_date"] == local_date.isoformat()
            )
            key += ":" + sha256("|".join(source_versions).encode()).hexdigest()[:16]
        previous = next(
            (
                run
                for run in tables["job_runs"]
                if run.get("logical_key") == key and run["status"] == "COMPLETED"
            ),
            None,
        )
        if previous:
            return {
                "id": previous["id"],
                "status": "COMPLETED",
                "deduplicated": True,
                "created": previous["created_count"],
            }
        if job_type == "DAILY_REPORT" and not any(
            run.get("logical_key")
            == f"{actor['organisationId']}:{project_id}:DAILY_CHECKIN:{local_date.isoformat()}"
            and run["status"] == "COMPLETED"
            for run in tables["job_runs"]
        ):
            raise HTTPException(409, "Run the daily check-in job before the report job")
        created = 0
        recipients = project_recipient_roles(tables, project)
        if job_type == "DAILY_REPORT":
            recipients.update(
                {
                    membership["employee_id"]: "ADMIN"
                    for membership in tables["memberships"]
                    if membership["organisation_id"] == actor["organisationId"]
                    and membership["role"] == "ADMIN"
                    and membership["status"] == "ACTIVE"
                }
            )
        dashboard = project_dashboard(tables, actor, project_id, business_now)
        origin = settings.frontend_origin.rstrip("/") if settings else ""
        for recipient_id, role in sorted(recipients.items()):
            if job_type == "DAILY_CHECKIN":
                existing = next(
                    (
                        row
                        for row in tables["daily_checkins"]
                        if row["project_id"] == project_id
                        and row["employee_id"] == recipient_id
                        and row["local_date"] == local_date.isoformat()
                    ),
                    None,
                )
                if existing:
                    content_id = existing["id"]
                else:
                    assigned = [
                        ticket
                        for ticket in dashboard["tickets"]
                        if recipient_id in ticket["assigneeIds"] and ticket["status"] != "DONE"
                    ]
                    content_id = str(uuid4())
                    tables["daily_checkins"].append(
                        {
                            "id": content_id,
                            "organisation_id": actor["organisationId"],
                            "employee_id": recipient_id,
                            "project_id": project_id,
                            "local_date": local_date.isoformat(),
                            "summary": "Open work: "
                            + ", ".join(f"{ticket['id']} {ticket['title']}" for ticket in assigned)
                            if assigned
                            else "No open assigned tickets in current project records.",
                            "blocker_notes": None,
                            "non_ticket_notes": "",
                            "tomorrow_plan": "",
                            "state": "DRAFT",
                            "submitted_at": None,
                            "version": 1,
                        }
                    )
                    created += 1
                notification_id = local_notification(
                    tables,
                    actor["organisationId"],
                    project_id,
                    recipient_id,
                    job_type,
                    local_date,
                    content_id,
                    business_now,
                )
                if settings and (existing is None or existing["state"] != "SUBMITTED"):
                    record_daily_email(
                        tables,
                        settings,
                        notification_id,
                        actor["organisationId"],
                        recipient_id,
                        checkin_email(project["name"], local_date, f"{origin}/#/work-entries"),
                    )
            else:
                own = [
                    ticket
                    for ticket in dashboard["tickets"]
                    if recipient_id in ticket["assigneeIds"]
                ]
                checkin = next(
                    (
                        row
                        for row in tables["daily_checkins"]
                        if row["project_id"] == project_id
                        and row["employee_id"] == recipient_id
                        and row["local_date"] == local_date.isoformat()
                    ),
                    None,
                )
                facts = {
                    "localDate": local_date.isoformat(),
                    "timezone": project["timezone"],
                    "checkinState": checkin["state"] if checkin else "MISSING",
                    "completedTodayIds": dashboard["completedTodayIds"]
                    if role in {"ADMIN", "MANAGER"}
                    else [
                        ticket["id"]
                        for ticket in own
                        if ticket["id"] in dashboard["completedTodayIds"]
                    ],
                    "openTicketIds": [
                        ticket["id"]
                        for ticket in (
                            dashboard["tickets"] if role in {"ADMIN", "MANAGER"} else own
                        )
                        if ticket["status"] not in {"DONE", "HOLD", "DROPPED"}
                    ],
                    "blockedTicketIds": [
                        ticket["id"]
                        for ticket in (
                            dashboard["tickets"] if role in {"ADMIN", "MANAGER"} else own
                        )
                        if ticket["status"] == "BLOCKED"
                    ],
                    "sourceCoverage": "CURRENT_PROJECT_STATE_AND_DATED_EVENTS",
                }
                report_id = str(uuid4())
                report_version = 1 + max(
                    (
                        row["version"]
                        for row in tables["reports"]
                        if row["project_id"] == project_id
                        and row["recipient_id"] == recipient_id
                        and row["local_date"] == local_date.isoformat()
                    ),
                    default=0,
                )
                tables["reports"].append(
                    {
                        "id": report_id,
                        "organisation_id": actor["organisationId"],
                        "project_id": project_id,
                        "recipient_id": recipient_id,
                        "role": role,
                        "local_date": local_date.isoformat(),
                        "version": report_version,
                        "facts": facts,
                        "created_at": business_now.isoformat(),
                        "status": "GENERATED_DETERMINISTIC",
                    }
                )
                notification_id = local_notification(
                    tables,
                    actor["organisationId"],
                    project_id,
                    recipient_id,
                    job_type,
                    local_date,
                    report_id,
                    business_now,
                    report_version,
                )
                if settings:
                    record_daily_email(
                        tables,
                        settings,
                        notification_id,
                        actor["organisationId"],
                        recipient_id,
                        report_email(
                            project["name"],
                            local_date,
                            f"{origin}/#/my-work",
                            project_scope=role in {"ADMIN", "MANAGER"},
                            completed=len(facts["completedTodayIds"]),
                            open_items=len(facts["openTicketIds"]),
                            blocked=len(facts["blockedTicketIds"]),
                            checkin_state=facts["checkinState"].lower(),
                        ),
                    )
                    incomplete_ids = set(facts["openTicketIds"])
                    private_tickets = [
                        (item["title"], item["status"].lower(), None)
                        for item in own
                        if item["id"] in incomplete_ids
                    ]
                    if private_tickets and report_version == 1:
                        record_daily_email(
                            tables,
                            settings,
                            notification_id,
                            actor["organisationId"],
                            recipient_id,
                            incomplete_email(
                                project["name"],
                                local_date,
                                f"{origin}/#/my-work",
                                private_tickets,
                            ),
                        )
                created += 1
        run = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "project_id": project_id,
            "job_type": job_type,
            "local_date": local_date.isoformat(),
            "logical_key": key,
            "status": "COMPLETED",
            "created_count": created,
            "started_at": business_now.isoformat(),
            "completed_at": business_now.isoformat(),
            "mode": "LOCAL_SIMULATED",
        }
        tables["job_runs"].append(run)
        return {"id": run["id"], "status": run["status"], "deduplicated": False, "created": created}


def submit_checkin(
    store,
    actor: dict,
    checkin_id: str,
    version: int,
    summary: str,
    non_ticket_notes: str,
    tomorrow_plan: str,
    blocker_notes: str | None,
    business_now: datetime,
) -> dict:
    if not summary.strip():
        raise HTTPException(422, "Summary is required")
    with store.transaction() as tables:
        checkin = find(tables["daily_checkins"], checkin_id)
        if (
            not checkin
            or checkin["organisation_id"] != actor["organisationId"]
            or checkin["employee_id"] != actor["employeeId"]
        ):
            raise HTTPException(404, "Check-in not found")
        if checkin["state"] == "SUBMITTED" or checkin["version"] != version:
            raise HTTPException(409, "Check-in state or version conflict")
        tables["checkin_versions"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "checkin_id": checkin_id,
                "version": checkin["version"],
                "summary": checkin["summary"],
                "state": checkin["state"],
                "recorded_at": business_now.isoformat(),
            }
        )
        checkin.update(
            {
                "summary": summary.strip(),
                "non_ticket_notes": non_ticket_notes,
                "tomorrow_plan": tomorrow_plan,
                "blocker_notes": blocker_notes,
                "state": "SUBMITTED",
                "submitted_at": business_now.isoformat(),
                "version": version + 1,
            }
        )
        if non_ticket_notes.strip():
            record_evidence(
                tables,
                actor["organisationId"],
                actor["employeeId"],
                checkin["project_id"],
                None,
                None,
                "NON_TICKET_WORK",
                business_now,
                "daily_checkins",
                checkin_id,
                checkin["version"],
                non_ticket_notes.strip(),
                "EMPLOYEE_CONFIRMED",
            )
        return checkin
