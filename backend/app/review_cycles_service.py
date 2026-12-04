from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException

from .audit_service import append_audit
from .services import find


def visible_templates(tables: dict, actor: dict) -> list[dict]:
    return [
        template
        for template in tables["review_templates"]
        if template["organisation_id"] == actor["organisationId"]
        and template["state"] == "PUBLISHED"
        and (
            template.get("target_employee_id") in {None, actor["employeeId"]}
            or actor["role"] == "ADMIN"
            or (
                actor["role"] == "MANAGER"
                and any(
                    row["employee_id"] == template.get("target_employee_id")
                    and row["manager_employee_id"] == actor["employeeId"]
                    and row.get("valid_to") is None
                    for row in tables["manager_assignments"]
                )
            )
        )
    ]


def _overlapping_managers(
    tables: dict, organisation_id: str, employee_id: str, start: date, end: date
) -> list[str]:
    reviewer_ids = {
        row["manager_employee_id"]
        for row in tables["manager_assignments"]
        if row["organisation_id"] == organisation_id
        and row["employee_id"] == employee_id
        and row["manager_employee_id"] != employee_id
        and date.fromisoformat(row["valid_from"][:10]) <= end
        and (row.get("valid_to") is None or date.fromisoformat(row["valid_to"][:10]) >= start)
    }
    return sorted(
        reviewer_id
        for reviewer_id in reviewer_ids
        if any(
            membership["organisation_id"] == organisation_id
            and membership["employee_id"] == reviewer_id
            and membership["role"] in {"MANAGER", "ADMIN"}
            and membership["status"] == "ACTIVE"
            for membership in tables["memberships"]
        )
    )


def _notify(
    tables: dict, organisation_id: str, recipient_id: str, key: str, content_ref: str, stamp: str
) -> None:
    if any(row["logical_key"] == key for row in tables["notifications"]):
        return
    notification_id = str(uuid4())
    tables["notifications"].append(
        {
            "id": notification_id,
            "organisation_id": organisation_id,
            "recipient_id": recipient_id,
            "policy_id": None,
            "logical_key": key,
            "content_ref": content_ref,
            "state": "UNREAD",
            "created_at": stamp,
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


def create_cycle(
    store,
    actor: dict,
    *,
    name: str,
    template_id: str,
    employee_ids: list[str],
    period_start: date,
    period_end: date,
    submission_start: date,
    submission_deadline: date,
    reviewer_deadline: date,
    approval_deadline: date,
    timezone: str,
    business_now: datetime,
) -> dict:
    if actor["role"] not in {"ADMIN", "MANAGER"}:
        raise HTTPException(403, "Admin or Manager role required")
    if not name.strip() or not employee_ids or len(employee_ids) != len(set(employee_ids)):
        raise HTTPException(422, "Cycle name and unique target employees are required")
    if not (
        period_start
        <= period_end
        < submission_start
        <= submission_deadline
        <= reviewer_deadline
        <= approval_deadline
    ):
        raise HTTPException(422, "Review cycle dates are out of order")
    try:
        local_today = business_now.astimezone(ZoneInfo(timezone)).date()
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(422, "Unknown timezone") from exc
    if approval_deadline < local_today:
        raise HTTPException(422, "Review cycle deadline is in the past")
    with store.transaction() as tables:
        template = find(tables["review_templates"], template_id)
        if (
            not template
            or template["organisation_id"] != actor["organisationId"]
            or template["state"] != "PUBLISHED"
        ):
            raise HTTPException(404, "Published template not found")
        if template.get("target_employee_id") and set(employee_ids) != {
            template["target_employee_id"]
        }:
            raise HTTPException(422, "Template target does not match employees")
        metrics = [row for row in tables["review_metrics"] if row["template_id"] == template_id]
        if (
            not metrics
            or sum(row["weight"] for row in metrics if row["field_type"] == "RATING") != 100
        ):
            raise HTTPException(409, "Published template rating weights must total 100")
        if any(
            row["organisation_id"] == actor["organisationId"]
            and row["name"].casefold() == name.strip().casefold()
            and row["period_start"] == period_start.isoformat()
            and row["period_end"] == period_end.isoformat()
            for row in tables["review_cycles"]
        ):
            raise HTTPException(409, "Review cycle already exists for this period")
        target_reviewers = []
        for employee_id in employee_ids:
            employee = find(tables["employees"], employee_id)
            if (
                not employee
                or employee["organisation_id"] != actor["organisationId"]
                or employee["status"] not in {"ACTIVE", "NOT_INVITED"}
            ):
                raise HTTPException(404, "Target employee not found")
            if employee_id == actor["employeeId"]:
                raise HTTPException(403, "Creator cannot assess themselves")
            role_matches = any(
                row["employee_id"] == employee_id
                and row["organisation_id"] == actor["organisationId"]
                and row["role"] == template.get("target_role")
                for row in tables["memberships"]
            ) or (
                employee["status"] == "NOT_INVITED"
                and template.get("target_role") == "CONTRIBUTOR"
                and any(
                    row["employee_id"] == employee_id and row["project_role"] == "CONTRIBUTOR"
                    for row in tables["project_memberships"]
                )
            )
            if template.get("target_role") and not role_matches:
                raise HTTPException(422, "Template role does not match target employee")
            reviewers = _overlapping_managers(
                tables, actor["organisationId"], employee_id, period_start, period_end
            )
            if actor["role"] == "MANAGER" and actor["employeeId"] not in reviewers:
                raise HTTPException(403, "Manager has no historical assignment to target employee")
            target_reviewers.append((employee_id, reviewers))
        cycle_id = str(uuid4())
        stamp = business_now.isoformat()
        cycle = {
            "id": cycle_id,
            "organisation_id": actor["organisationId"],
            "name": name.strip(),
            "creator_id": actor["employeeId"],
            "scope_project_id": None,
            "period_start": period_start.isoformat(),
            "period_end": period_end.isoformat(),
            "submission_start": submission_start.isoformat(),
            "submission_deadline": submission_deadline.isoformat(),
            "reviewer_deadline": reviewer_deadline.isoformat(),
            "approval_deadline": approval_deadline.isoformat(),
            "timezone": timezone,
            "state": "SCHEDULED" if local_today < submission_start else "ACTIVE",
            "consolidation_method": "EXPLICIT_WEIGHTS",
            "common_scale": 10,
            "template_id": template_id,
        }
        tables["review_cycles"].append(cycle)
        for employee_id, reviewers in target_reviewers:
            if not reviewers:
                tables["review_cycle_exceptions"].append(
                    {
                        "id": str(uuid4()),
                        "organisation_id": actor["organisationId"],
                        "cycle_id": cycle_id,
                        "employee_id": employee_id,
                        "reason": "No active reviewer with historical manager assignment in evaluation period",
                        "state": "UNRESOLVED",
                    }
                )
                _notify(
                    tables,
                    actor["organisationId"],
                    actor["employeeId"],
                    f"cycle:{cycle_id}:unresolved:{employee_id}",
                    cycle_id,
                    stamp,
                )
                continue
            base, remainder = divmod(100, len(reviewers))
            for index, reviewer_id in enumerate(reviewers):
                assignment_id = str(uuid4())
                tables["review_assignments"].append(
                    {
                        "id": assignment_id,
                        "organisation_id": actor["organisationId"],
                        "cycle_id": cycle_id,
                        "employee_id": employee_id,
                        "reviewer_id": reviewer_id,
                        "effective_template_id": template_id,
                        "reviewer_weight": base + (1 if index < remainder else 0),
                        "state": "DRAFT",
                    }
                )
                employee_projects = {
                    row["project_id"]
                    for row in tables["project_memberships"]
                    if row["employee_id"] == employee_id
                    and date.fromisoformat(row["valid_from"][:10]) <= period_end
                    and (
                        row.get("valid_to") is None
                        or date.fromisoformat(row["valid_to"][:10]) >= period_start
                    )
                }
                reviewer_projects = {
                    row["project_id"]
                    for row in tables["project_memberships"]
                    if row["employee_id"] == reviewer_id
                    and row["project_role"] == "MANAGER"
                    and date.fromisoformat(row["valid_from"][:10]) <= period_end
                    and (
                        row.get("valid_to") is None
                        or date.fromisoformat(row["valid_to"][:10]) >= period_start
                    )
                }
                for project_id in sorted(employee_projects & reviewer_projects):
                    tables["review_assignment_projects"].append(
                        {
                            "id": str(uuid4()),
                            "organisation_id": actor["organisationId"],
                            "assignment_id": assignment_id,
                            "project_id": project_id,
                        }
                    )
                for form_type, author_id in (("SELF", employee_id), ("MANAGER", reviewer_id)):
                    tables["review_forms"].append(
                        {
                            "id": str(uuid4()),
                            "organisation_id": actor["organisationId"],
                            "assignment_id": assignment_id,
                            "form_type": form_type,
                            "author_id": author_id,
                            "state": "DRAFT",
                            "submitted_at": None,
                            "version": 1,
                            "supersedes_id": None,
                        }
                    )
                _notify(
                    tables,
                    actor["organisationId"],
                    reviewer_id,
                    f"cycle:{cycle_id}:reviewer:{assignment_id}",
                    assignment_id,
                    stamp,
                )
            _notify(
                tables,
                actor["organisationId"],
                employee_id,
                f"cycle:{cycle_id}:employee:{employee_id}",
                cycle_id,
                stamp,
            )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REVIEW_CYCLE_CREATED",
            "review_cycle",
            cycle_id,
            after={
                "target_count": len(employee_ids),
                "assignment_count": sum(len(items) for _, items in target_reviewers),
            },
            occurred_at=business_now,
        )
        return {
            "cycle": cycle,
            "assignmentCount": sum(len(items) for _, items in target_reviewers),
            "unresolvedEmployeeIds": [
                employee_id for employee_id, reviewers in target_reviewers if not reviewers
            ],
        }


def activate_cycle(store, actor: dict, cycle_id: str, business_now: datetime) -> dict:
    with store.transaction() as tables:
        cycle = find(tables["review_cycles"], cycle_id)
        if not cycle or cycle["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Review cycle not found")
        if actor["role"] != "ADMIN" and not (
            actor["role"] == "MANAGER" and cycle["creator_id"] == actor["employeeId"]
        ):
            raise HTTPException(403, "Cycle owner or Admin required")
        today = business_now.astimezone(ZoneInfo(cycle["timezone"])).date()
        if cycle["state"] != "SCHEDULED" or not (
            date.fromisoformat(cycle["submission_start"])
            <= today
            <= date.fromisoformat(cycle["approval_deadline"])
        ):
            raise HTTPException(409, "Cycle is not ready to activate")
        cycle["state"] = "ACTIVE"
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REVIEW_CYCLE_ACTIVATED",
            "review_cycle",
            cycle_id,
            occurred_at=business_now,
        )
        return cycle


def list_reviewer_exceptions(store, actor: dict, cycle_id: str) -> list[dict]:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin exception access required")
    tables = store.snapshot()["tables"]
    cycle = find(tables["review_cycles"], cycle_id)
    if not cycle or cycle["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Review cycle not found")
    return [row for row in tables["review_cycle_exceptions"] if row["cycle_id"] == cycle_id]


def resolve_reviewer_exception(
    store,
    actor: dict,
    cycle_id: str,
    exception_id: str,
    reviewer_id: str,
    project_ids: list[str],
    reason: str,
    business_now: datetime,
) -> dict:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin exception resolution required")
    if len(reason.strip()) < 5 or not project_ids or len(project_ids) != len(set(project_ids)):
        raise HTTPException(422, "Reason and distinct project scope are required")
    with store.transaction() as tables:
        cycle = find(tables["review_cycles"], cycle_id)
        if not cycle or cycle["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Review cycle not found")
        exception = find(tables["review_cycle_exceptions"], exception_id)
        if not exception or exception["cycle_id"] != cycle_id:
            raise HTTPException(404, "Reviewer exception not found")
        if cycle["state"] != "ACTIVE" or exception["state"] != "UNRESOLVED":
            raise HTTPException(409, "Reviewer exception is not resolvable")
        employee_id = exception["employee_id"]
        if reviewer_id == employee_id:
            raise HTTPException(403, "Employee cannot review themselves")
        if any(
            row["cycle_id"] == cycle_id and row["employee_id"] == employee_id
            for row in tables["review_assignments"]
        ):
            raise HTTPException(409, "Employee already has reviewer assignments")
        reviewer = find(tables["employees"], reviewer_id)
        if (
            not reviewer
            or reviewer["organisation_id"] != actor["organisationId"]
            or reviewer["status"] != "ACTIVE"
        ):
            raise HTTPException(404, "Reviewer not found")
        if not any(
            row["organisation_id"] == actor["organisationId"]
            and row["employee_id"] == reviewer_id
            and row["role"] == "MANAGER"
            and row["status"] == "ACTIVE"
            for row in tables["memberships"]
        ):
            raise HTTPException(422, "Reviewer needs an active Manager membership")
        start, end = (
            date.fromisoformat(cycle["period_start"]),
            date.fromisoformat(cycle["period_end"]),
        )
        employee_projects = {
            row["project_id"]
            for row in tables["project_memberships"]
            if row["employee_id"] == employee_id
            and date.fromisoformat(row["valid_from"][:10]) <= end
            and (row.get("valid_to") is None or date.fromisoformat(row["valid_to"][:10]) >= start)
        }
        if not set(project_ids) <= employee_projects:
            raise HTTPException(
                422, "Project scope must match employee history in the review period"
            )
        assignment_id = str(uuid4())
        stamp = business_now.isoformat()
        assignment = {
            "id": assignment_id,
            "organisation_id": actor["organisationId"],
            "cycle_id": cycle_id,
            "employee_id": employee_id,
            "reviewer_id": reviewer_id,
            "effective_template_id": cycle["template_id"],
            "reviewer_weight": 100,
            "state": "DRAFT",
            "scope_override": True,
        }
        tables["review_assignments"].append(assignment)
        for project_id in project_ids:
            tables["review_assignment_projects"].append(
                {
                    "id": str(uuid4()),
                    "organisation_id": actor["organisationId"],
                    "assignment_id": assignment_id,
                    "project_id": project_id,
                }
            )
        for form_type, author_id in (("SELF", employee_id), ("MANAGER", reviewer_id)):
            tables["review_forms"].append(
                {
                    "id": str(uuid4()),
                    "organisation_id": actor["organisationId"],
                    "assignment_id": assignment_id,
                    "form_type": form_type,
                    "author_id": author_id,
                    "state": "DRAFT",
                    "submitted_at": None,
                    "version": 1,
                    "supersedes_id": None,
                }
            )
        exception.update(
            {
                "state": "RESOLVED",
                "resolved_at": stamp,
                "resolved_by": actor["employeeId"],
                "resolution_reason": reason.strip(),
                "assignment_id": assignment_id,
            }
        )
        for recipient_id in (employee_id, reviewer_id):
            _notify(
                tables,
                actor["organisationId"],
                recipient_id,
                f"cycle:{cycle_id}:resolved:{assignment_id}:{recipient_id}",
                assignment_id,
                stamp,
            )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REVIEW_EXCEPTION_RESOLVED",
            "review_cycle_exception",
            exception_id,
            after={
                "assignment_id": assignment_id,
                "reviewer_id": reviewer_id,
                "project_ids": project_ids,
            },
            reason=reason.strip(),
            occurred_at=business_now,
        )
        return {"exception": exception, "assignment": assignment}


def reassign_reviewer(
    store,
    actor: dict,
    assignment_id: str,
    reviewer_id: str,
    reason: str,
    business_now: datetime,
) -> dict:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin reviewer reassignment required")
    if len(reason.strip()) < 5:
        raise HTTPException(422, "Reassignment reason is required")
    with store.transaction() as tables:
        previous = find(tables["review_assignments"], assignment_id)
        if not previous or previous["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Review assignment not found")
        cycle = find(tables["review_cycles"], previous["cycle_id"])
        if cycle["state"] != "ACTIVE" or previous["state"] in {"REPLACED", "PUBLISHED"}:
            raise HTTPException(409, "Review assignment is not replaceable")
        if any(
            row["cycle_id"] == cycle["id"] and row["employee_id"] == previous["employee_id"]
            for row in tables["review_results"]
        ):
            raise HTTPException(409, "Approved result cannot be reassigned")
        if reviewer_id == previous["employee_id"]:
            raise HTTPException(403, "Employee cannot review themselves")
        if reviewer_id == previous["reviewer_id"] or any(
            row["cycle_id"] == cycle["id"]
            and row["employee_id"] == previous["employee_id"]
            and row["reviewer_id"] == reviewer_id
            and row["state"] != "REPLACED"
            for row in tables["review_assignments"]
        ):
            raise HTTPException(409, "Reviewer already has an active assignment")
        reviewer = find(tables["employees"], reviewer_id)
        if not reviewer or reviewer["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Replacement reviewer not found")
        if not any(
            row["organisation_id"] == actor["organisationId"]
            and row["employee_id"] == reviewer_id
            and row["role"] == "MANAGER"
            and row["status"] == "ACTIVE"
            for row in tables["memberships"]
        ):
            raise HTTPException(422, "Replacement reviewer needs an active Manager membership")
        new_id = str(uuid4())
        previous["state"] = "REPLACED"
        previous["replaced_by_assignment_id"] = new_id
        previous["replaced_at"] = business_now.isoformat()
        current = {
            "id": new_id,
            "organisation_id": actor["organisationId"],
            "cycle_id": cycle["id"],
            "employee_id": previous["employee_id"],
            "reviewer_id": reviewer_id,
            "effective_template_id": previous["effective_template_id"],
            "reviewer_weight": previous["reviewer_weight"],
            "state": "DRAFT",
            "replaces_assignment_id": previous["id"],
            "scope_override": True,
        }
        tables["review_assignments"].append(current)
        for link in list(tables["review_assignment_projects"]):
            if link["assignment_id"] == previous["id"]:
                tables["review_assignment_projects"].append(
                    {
                        "id": str(uuid4()),
                        "organisation_id": actor["organisationId"],
                        "assignment_id": new_id,
                        "project_id": link["project_id"],
                    }
                )
        for form_type, author_id in (("SELF", previous["employee_id"]), ("MANAGER", reviewer_id)):
            tables["review_forms"].append(
                {
                    "id": str(uuid4()),
                    "organisation_id": actor["organisationId"],
                    "assignment_id": new_id,
                    "form_type": form_type,
                    "author_id": author_id,
                    "state": "DRAFT",
                    "submitted_at": None,
                    "version": 1,
                    "supersedes_id": None,
                }
            )
        stamp = business_now.isoformat()
        _notify(
            tables,
            actor["organisationId"],
            reviewer_id,
            f"cycle:{cycle['id']}:reviewer:{new_id}",
            new_id,
            stamp,
        )
        _notify(
            tables,
            actor["organisationId"],
            previous["employee_id"],
            f"cycle:{cycle['id']}:reassigned:{new_id}",
            new_id,
            stamp,
        )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REVIEWER_REASSIGNED",
            "review_assignment",
            new_id,
            before={"reviewer_id": previous["reviewer_id"], "assignment_id": previous["id"]},
            after={"reviewer_id": reviewer_id, "assignment_id": new_id},
            reason=reason.strip(),
            occurred_at=business_now,
        )
        return {"assignment": current, "previousAssignmentId": previous["id"]}
