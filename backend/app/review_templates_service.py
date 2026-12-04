from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException

from .audit_service import append_audit
from .services import find

LOCKED_FIELDS = (
    "metric_key",
    "title",
    "rubric",
    "field_type",
    "max_score",
    "weight",
    "required",
    "locked",
    "sort_order",
)


def create_template(
    store,
    actor: dict,
    *,
    name: str,
    target_role: str,
    target_employee_id: str | None,
    parent_template_id: str | None,
    metrics: list[dict],
    business_now: datetime,
) -> dict:
    if actor["role"] not in {"ADMIN", "MANAGER"}:
        raise HTTPException(403, "Admin or Manager role required")
    if not metrics or len(metrics) > 50:
        raise HTTPException(422, "Template needs 1 to 50 metrics")
    keys = [row["metric_key"] for row in metrics]
    orders = [row["sort_order"] for row in metrics]
    if len(keys) != len(set(keys)) or len(orders) != len(set(orders)):
        raise HTTPException(422, "Metric keys and order must be unique")
    if any(
        not row["title"].strip()
        or not row["rubric"].strip()
        or row["weight"] < 0
        or row["weight"] > 100
        or row["sort_order"] < 0
        or (row["field_type"] == "RATING" and (row["max_score"] is None or row["max_score"] <= 0))
        or (row["field_type"] == "TEXT" and row["weight"] != 0)
        for row in metrics
    ):
        raise HTTPException(422, "Invalid metric definition")
    if sum(row["weight"] for row in metrics if row["field_type"] == "RATING") != 100:
        raise HTTPException(422, "Rating metric weights must total 100")
    with store.transaction() as tables:
        parent = None
        if parent_template_id:
            parent = find(tables["review_templates"], parent_template_id)
            if (
                not parent
                or parent["organisation_id"] != actor["organisationId"]
                or parent["state"] != "PUBLISHED"
            ):
                raise HTTPException(404, "Published parent template not found")
        if actor["role"] == "MANAGER":
            if not parent or not target_employee_id or target_employee_id == actor["employeeId"]:
                raise HTTPException(
                    403,
                    "Manager customization requires another assigned employee and a parent template",
                )
            if not any(
                row["organisation_id"] == actor["organisationId"]
                and row["employee_id"] == target_employee_id
                and row["manager_employee_id"] == actor["employeeId"]
                and row.get("valid_to") is None
                for row in tables["manager_assignments"]
            ):
                raise HTTPException(403, "Manager is not assigned to target employee")
            if target_role != parent["target_role"]:
                raise HTTPException(422, "Target role must match parent template")
        if target_employee_id:
            employee = find(tables["employees"], target_employee_id)
            if not employee or employee["organisation_id"] != actor["organisationId"]:
                raise HTTPException(404, "Target employee not found")
        if parent:
            previous = {
                row["metric_key"]: row
                for row in tables["review_metrics"]
                if row["template_id"] == parent_template_id and row["locked"]
            }
            current = {row["metric_key"]: row for row in metrics}
            if any(
                key not in current
                or any(current[key][field] != old[field] for field in LOCKED_FIELDS)
                for key, old in previous.items()
            ):
                raise HTTPException(422, "Locked common metrics must be preserved")
            if actor["role"] == "MANAGER" and any(
                row["locked"] and row["metric_key"] not in previous for row in metrics
            ):
                raise HTTPException(403, "Manager cannot add locked common metrics")
        template_id = str(uuid4())
        template = {
            "id": template_id,
            "organisation_id": actor["organisationId"],
            "name": name.strip(),
            "target_role": target_role,
            "target_employee_id": target_employee_id,
            "owner_employee_id": actor["employeeId"],
            "version": parent["version"] + 1 if parent else 1,
            "state": "PUBLISHED",
            "parent_template_id": parent_template_id,
        }
        tables["review_templates"].append(template)
        created_metrics = []
        for metric in metrics:
            row = {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "template_id": template_id,
                **metric,
            }
            tables["review_metrics"].append(row)
            created_metrics.append(row)
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REVIEW_TEMPLATE_PUBLISHED",
            "review_template",
            template_id,
            after={"version": template["version"], "metric_keys": keys},
            occurred_at=business_now,
        )
        return {"template": template, "metrics": created_metrics}
