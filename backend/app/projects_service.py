from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException

from .audit_service import append_audit
from .services import find


def create_manual_project(
    store,
    actor: dict,
    *,
    name: str,
    timezone: str,
    calendar_id: str,
    manager_ids: list[str],
    member_ids: list[str],
    primary_manager_id: str | None,
    worklog_required: bool,
    business_now: datetime,
) -> dict:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin project onboarding required")
    if (
        not name.strip()
        or len(manager_ids) != len(set(manager_ids))
        or len(member_ids) != len(set(member_ids))
    ):
        raise HTTPException(422, "Project name and unique manager/member IDs are required")
    if set(manager_ids) & set(member_ids):
        raise HTTPException(422, "A person cannot have two roles in one project membership")
    if primary_manager_id and primary_manager_id not in manager_ids:
        raise HTTPException(422, "Primary manager must be a selected manager")
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(422, "Unknown project timezone") from exc
    with store.transaction() as tables:
        calendar = find(tables["work_calendars"], calendar_id)
        if not calendar or calendar["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Work calendar not found")
        if any(
            row["organisation_id"] == actor["organisationId"]
            and row["name"].casefold() == name.strip().casefold()
            and row["status"] == "ACTIVE"
            for row in tables["projects"]
        ):
            raise HTTPException(409, "An active project already has this name")
        for employee_id in manager_ids + member_ids:
            employee = find(tables["employees"], employee_id)
            if not employee or employee["organisation_id"] != actor["organisationId"]:
                raise HTTPException(404, "Project member not found")
            if employee["status"] not in {"ACTIVE", "NOT_INVITED"}:
                raise HTTPException(422, "Project member is inactive")
        for manager_id in manager_ids:
            if not any(
                membership["employee_id"] == manager_id
                and membership["organisation_id"] == actor["organisationId"]
                and membership["role"] in {"ADMIN", "MANAGER"}
                and membership["status"] == "ACTIVE"
                for membership in tables["memberships"]
            ):
                raise HTTPException(422, "Selected manager lacks an active manager role")
        project_id, policy_id = str(uuid4()), str(uuid4())
        stamp = business_now.isoformat()
        project = {
            "id": project_id,
            "organisation_id": actor["organisationId"],
            "name": name.strip(),
            "provider_type": "manual",
            "timezone": timezone,
            "status": "ACTIVE",
            "external_ref": None,
            "policy_version_id": policy_id,
        }
        policy = {
            "id": policy_id,
            "organisation_id": actor["organisationId"],
            "project_id": project_id,
            "effective_from": stamp,
            "version": 1,
            "worklog_required": worklog_required,
            "calendar_id": calendar_id,
            "work_minutes_per_day": calendar["work_minutes_per_day"],
            "overhead_rules": {},
            "closure_rules": {"manual_close": True},
            "changed_by": actor["employeeId"],
        }
        tables["projects"].append(project)
        tables["project_policy_versions"].append(policy)
        for employee_id in manager_ids + member_ids:
            tables["project_memberships"].append(
                {
                    "id": str(uuid4()),
                    "organisation_id": actor["organisationId"],
                    "project_id": project_id,
                    "employee_id": employee_id,
                    "project_role": "MANAGER" if employee_id in manager_ids else "CONTRIBUTOR",
                    "primary_manager": employee_id == primary_manager_id,
                    "valid_from": stamp,
                    "valid_to": None,
                }
            )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "MANUAL_PROJECT_CREATED",
            "project",
            project_id,
            after={"manager_count": len(manager_ids), "member_count": len(member_ids)},
            occurred_at=business_now,
        )
        return project
