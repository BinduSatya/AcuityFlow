from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException


def record_evidence(
    tables: dict,
    organisation_id: str,
    employee_id: str,
    project_id: str | None,
    sprint_id: str | None,
    ticket_id: str | None,
    kind: str,
    occurred_at: datetime,
    source_type: str,
    source_id: str,
    source_version: int,
    summary: str,
    verification: str = "OBSERVED",
) -> dict:
    existing_links = [
        link
        for link in tables["evidence_source_links"]
        if link["source_type"] == source_type
        and link["source_id"] == source_id
        and link["source_version"] == source_version
    ]
    for link in existing_links:
        row = next(
            (
                item
                for item in tables["evidence"]
                if item["id"] == link["evidence_id"] and item["employee_id"] == employee_id
            ),
            None,
        )
        if row:
            return row
    evidence = {
        "id": str(uuid4()),
        "organisation_id": organisation_id,
        "employee_id": employee_id,
        "project_id": project_id,
        "sprint_id": sprint_id,
        "ticket_id": ticket_id,
        "type": kind,
        "occurred_at": occurred_at.isoformat(),
        "ingested_at": occurred_at.isoformat(),
        "source_url": None,
        "source_version": source_version,
        "summary": summary,
        "verification_state": verification,
        "visibility": "REVIEW_SHARED",
        "supersedes_id": None,
    }
    tables["evidence"].append(evidence)
    tables["evidence_source_links"].append(
        {
            "id": str(uuid4()),
            "organisation_id": organisation_id,
            "evidence_id": evidence["id"],
            "source_type": source_type,
            "source_id": source_id,
            "source_version": source_version,
        }
    )
    project_managers = {
        row["employee_id"]
        for row in tables["project_memberships"]
        if row["project_id"] == project_id
        and row["project_role"] == "MANAGER"
        and datetime.fromisoformat(row["valid_from"]) <= occurred_at
        and (not row.get("valid_to") or datetime.fromisoformat(row["valid_to"]) > occurred_at)
    }
    for assignment in tables["manager_assignments"]:
        if (
            assignment["employee_id"] != employee_id
            or assignment["manager_employee_id"] not in project_managers
        ):
            continue
        if datetime.fromisoformat(assignment["valid_from"]) > occurred_at or (
            assignment.get("valid_to")
            and datetime.fromisoformat(assignment["valid_to"]) <= occurred_at
        ):
            continue
        tables["evidence_manager_links"].append(
            {
                "id": str(uuid4()),
                "organisation_id": organisation_id,
                "evidence_id": evidence["id"],
                "manager_id": assignment["manager_employee_id"],
                "assignment_id": assignment["id"],
                "attribution_scope": project_id,
                "effective_at": occurred_at.isoformat(),
            }
        )
    return evidence


def list_evidence(
    tables: dict, actor: dict, employee_id: str | None, start: str | None, end: str | None
) -> list[dict]:
    target = employee_id or actor["employeeId"]
    if target != actor["employeeId"] and actor["role"] not in {"ADMIN", "MANAGER"}:
        raise HTTPException(404, "Evidence not found")
    manager_ids = {
        link["evidence_id"]
        for link in tables["evidence_manager_links"]
        if link["manager_id"] == actor["employeeId"]
    }
    result = []
    for row in tables["evidence"]:
        if row["organisation_id"] != actor["organisationId"] or row["employee_id"] != target:
            continue
        if start and row["occurred_at"][:10] < start or end and row["occurred_at"][:10] > end:
            continue
        if row["visibility"] == "PRIVATE" and actor["employeeId"] != target:
            continue
        if (
            actor["role"] == "MANAGER"
            and target != actor["employeeId"]
            and row["id"] not in manager_ids
        ):
            continue
        result.append(row)
    return sorted(result, key=lambda item: (item["occurred_at"], item["id"]), reverse=True)
