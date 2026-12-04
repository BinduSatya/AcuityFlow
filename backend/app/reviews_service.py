import copy
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

from fastapi import HTTPException

from .audit_service import append_audit
from .services import find

CRITERION_EVIDENCE_TYPES = {
    "delivery": {"TASK_DELIVERY", "NON_TICKET_WORK"},
    "quality": {"CODE_REVIEW", "QUALITY", "COLLABORATION"},
    "learning": {"LEARNING", "RETROSPECTIVE"},
}


def assignment_context(tables: dict, actor: dict, assignment_id: str) -> tuple[dict, dict]:
    assignment = find(tables["review_assignments"], assignment_id)
    if not assignment or assignment["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Review assignment not found")
    cycle = find(tables["review_cycles"], assignment["cycle_id"])
    if actor["role"] != "ADMIN" and actor["employeeId"] not in {
        assignment["employee_id"],
        assignment["reviewer_id"],
    }:
        raise HTTPException(404, "Review assignment not found")
    return assignment, cycle


def visible_assignments(tables: dict, actor: dict) -> list[dict]:
    return [
        assignment
        for assignment in tables["review_assignments"]
        if assignment["organisation_id"] == actor["organisationId"]
        and (
            actor["role"] == "ADMIN"
            or actor["employeeId"] in {assignment["employee_id"], assignment["reviewer_id"]}
        )
    ]


def review_detail(tables: dict, actor: dict, assignment_id: str) -> dict:
    assignment, cycle = assignment_context(tables, actor, assignment_id)
    published = any(
        result["cycle_id"] == cycle["id"]
        and result["employee_id"] == assignment["employee_id"]
        and result.get("published_at")
        for result in tables["review_results"]
    )
    forms = [form for form in tables["review_forms"] if form["assignment_id"] == assignment_id]
    if (
        actor["employeeId"] == assignment["employee_id"]
        and actor["role"] != "ADMIN"
        and not published
    ):
        forms = [form for form in forms if form["form_type"] == "SELF"]
    elif (
        actor["employeeId"] == assignment["reviewer_id"]
        and actor["role"] != "ADMIN"
        and not published
    ):
        forms = [
            form for form in forms if form["form_type"] == "MANAGER" or form["state"] == "SUBMITTED"
        ]
    metrics = [
        metric
        for metric in tables["review_metrics"]
        if metric["template_id"] == assignment["effective_template_id"]
    ]
    visible_sources = {row["id"] for row in evidence_for_assignment(tables, actor, assignment_id)}
    linked_sources: dict[str, list[str]] = {}
    for link in tables["review_evidence_links"]:
        if link["evidence_id"] in visible_sources:
            linked_sources.setdefault(link["response_id"], []).append(link["evidence_id"])
    return {
        "assignment": assignment,
        "cycle": cycle,
        "metrics": metrics,
        "forms": [
            {
                **form,
                "responses": [
                    {**response, "evidence_ids": linked_sources.get(response["id"], [])}
                    for response in tables["review_responses"]
                    if response["form_id"] == form["id"]
                ],
                "attachments": [
                    find(tables["attachments"], link["attachment_id"])
                    for link in tables["review_attachment_links"]
                    if link["form_id"] == form["id"]
                ],
            }
            for form in forms
        ],
    }


def evidence_for_assignment(tables: dict, actor: dict, assignment_id: str) -> list[dict]:
    assignment, cycle = assignment_context(tables, actor, assignment_id)
    manager = actor["employeeId"] == assignment["reviewer_id"] and actor["role"] != "ADMIN"
    permitted = {
        link["evidence_id"]
        for link in tables["evidence_manager_links"]
        if link["manager_id"] == assignment["reviewer_id"]
    }
    assigned_projects = {
        link["project_id"]
        for link in tables["review_assignment_projects"]
        if link["assignment_id"] == assignment_id
    }
    return [
        row
        for row in tables["evidence"]
        if row["organisation_id"] == actor["organisationId"]
        and row["employee_id"] == assignment["employee_id"]
        and cycle["period_start"] <= row["occurred_at"][:10] <= cycle["period_end"]
        and row["visibility"] == "REVIEW_SHARED"
        and (
            not manager
            or (
                row["project_id"] in assigned_projects
                if assignment.get("scope_override")
                else row["id"] in permitted
            )
        )
    ]


def field_draft(tables: dict, actor: dict, assignment_id: str, metric_id: str) -> dict:
    assignment, _ = assignment_context(tables, actor, assignment_id)
    metric = find(tables["review_metrics"], metric_id)
    if not metric or metric["template_id"] != assignment["effective_template_id"]:
        raise HTTPException(404, "Metric not found")
    evidence = evidence_for_assignment(tables, actor, assignment_id)
    kinds = CRITERION_EVIDENCE_TYPES.get(metric["metric_key"], set())
    title = metric["title"].casefold().strip()
    relevant = [
        row
        for row in evidence
        if row["type"] in kinds or (title and title in row["summary"].casefold())
    ]
    relevant.sort(key=lambda row: (row["occurred_at"], row["id"]), reverse=True)
    sources = relevant[:5]
    if sources:
        observations = " ".join(
            f"[{row['id']}] {row['summary']} ({row['verification_state']})." for row in sources
        )
        draft = f"{observations} Assess the impact against the criterion rubric."
    else:
        draft = "Insufficient period evidence for this field. Add a relevant work example."
    return {
        "draftText": draft,
        "suggestedScore": None,
        "citations": [{"type": "evidence", "id": row["id"]} for row in sources],
        "mode": "DETERMINISTIC",
    }


def form_context(tables: dict, actor: dict, form_id: str) -> tuple[dict, dict, dict]:
    form = find(tables["review_forms"], form_id)
    if not form or form["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Review form not found")
    assignment, cycle = assignment_context(tables, actor, form["assignment_id"])
    if form["author_id"] != actor["employeeId"]:
        raise HTTPException(404, "Review form not found")
    if assignment["state"] == "REPLACED":
        raise HTTPException(409, "Replaced review assignment is read only")
    return form, assignment, cycle


def save_response(
    store,
    actor: dict,
    form_id: str,
    metric_id: str,
    version: int,
    response_text: str,
    human_score: Decimal | None,
    rationale: str,
    evidence_ids: list[str] | None = None,
) -> dict:
    with store.transaction() as tables:
        form, assignment, cycle = form_context(tables, actor, form_id)
        if cycle["state"] != "ACTIVE" or form["state"] != "DRAFT" or form["version"] != version:
            raise HTTPException(409, "Review form is not editable at this version")
        metric = find(tables["review_metrics"], metric_id)
        if not metric or metric["template_id"] != assignment["effective_template_id"]:
            raise HTTPException(404, "Metric not found")
        if human_score is not None and (
            metric["field_type"] != "RATING"
            or human_score < 0
            or human_score > Decimal(str(metric["max_score"]))
        ):
            raise HTTPException(422, "Score outside metric scale")
        sources: dict[str, dict] | None = None
        if evidence_ids is not None:
            allowed = {
                row["id"]: row for row in evidence_for_assignment(tables, actor, assignment["id"])
            }
            if any(source_id not in allowed for source_id in evidence_ids):
                raise HTTPException(404, "Review evidence not available for this assignment")
            sources = {source_id: allowed[source_id] for source_id in evidence_ids}
        response = next(
            (
                row
                for row in tables["review_responses"]
                if row["form_id"] == form_id and row["metric_id"] == metric_id
            ),
            None,
        )
        if response:
            response.update(
                {
                    "response_text": response_text,
                    "human_score": float(human_score) if human_score is not None else None,
                    "rationale": rationale,
                    "version": response["version"] + 1,
                }
            )
        else:
            response = {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "form_id": form_id,
                "metric_id": metric_id,
                "response_text": response_text,
                "human_score": float(human_score) if human_score is not None else None,
                "rationale": rationale,
                "version": 1,
            }
            tables["review_responses"].append(response)
        if sources is not None:
            tables["review_evidence_links"][:] = [
                row
                for row in tables["review_evidence_links"]
                if row["response_id"] != response["id"]
            ]
            for source_id, source in sources.items():
                tables["review_evidence_links"].append(
                    {
                        "id": str(uuid4()),
                        "organisation_id": actor["organisationId"],
                        "response_id": response["id"],
                        "evidence_id": source_id,
                        "evidence_version": source["source_version"],
                    }
                )
        form["version"] += 1
        return {"formVersion": form["version"], "response": response}


def score_form(tables: dict, form: dict, common_scale: int) -> dict:
    assignment = find(tables["review_assignments"], form["assignment_id"])
    metrics = [
        metric
        for metric in tables["review_metrics"]
        if metric["template_id"] == assignment["effective_template_id"]
    ]
    responses = {
        row["metric_id"]: row for row in tables["review_responses"] if row["form_id"] == form["id"]
    }
    covered = Decimal(0)
    fraction = Decimal(0)
    missing_required = []
    for metric in metrics:
        response = responses.get(metric["id"])
        is_rating = metric["field_type"] == "RATING"
        if (
            not response
            or not response.get("response_text", "").strip()
            or (is_rating and response.get("human_score") is None)
        ):
            if metric["required"]:
                missing_required.append(metric["id"])
            continue
        if not is_rating:
            continue
        weight = Decimal(str(metric["weight"]))
        covered += weight
        fraction += (
            Decimal(str(response["human_score"]))
            / Decimal(str(metric["max_score"]))
            * weight
            / Decimal(100)
        )
    score = (fraction * Decimal(common_scale)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {"score": score, "coveredWeight": covered, "missingRequired": missing_required}


def submit_form(store, actor: dict, form_id: str, version: int, business_now: datetime) -> dict:
    with store.transaction() as tables:
        form, assignment, cycle = form_context(tables, actor, form_id)
        if cycle["state"] != "ACTIVE" or form["state"] != "DRAFT" or form["version"] != version:
            raise HTTPException(409, "Review form state or version conflict")
        if form["form_type"] == "MANAGER" and not any(
            row["assignment_id"] == assignment["id"]
            and row["form_type"] == "SELF"
            and row["state"] == "SUBMITTED"
            for row in tables["review_forms"]
        ):
            raise HTTPException(409, "Self review must be submitted first")
        score = score_form(tables, form, cycle["common_scale"])
        if score["missingRequired"]:
            raise HTTPException(422, "Required review metrics are incomplete")
        form["state"] = "SUBMITTED"
        form["submitted_at"] = business_now.isoformat()
        form["version"] += 1
        assignment["state"] = (
            "MANAGER_SUBMITTED" if form["form_type"] == "MANAGER" else "SELF_SUBMITTED"
        )
        recipients = (
            [assignment["reviewer_id"]]
            if form["form_type"] == "SELF"
            else [
                row["employee_id"]
                for row in tables["memberships"]
                if row["organisation_id"] == actor["organisationId"]
                and row["role"] == "ADMIN"
                and row["status"] == "ACTIVE"
                and row["employee_id"] != actor["employeeId"]
            ]
        )
        for recipient_id in set(recipients):
            notification_id = str(uuid4())
            tables["notifications"].append(
                {
                    "id": notification_id,
                    "organisation_id": actor["organisationId"],
                    "recipient_id": recipient_id,
                    "policy_id": None,
                    "logical_key": f"review-submitted:{form_id}:{form['version']}:{recipient_id}",
                    "content_ref": form_id,
                    "state": "UNREAD",
                    "created_at": business_now.isoformat(),
                }
            )
            tables["delivery_attempts"].append(
                {
                    "id": str(uuid4()),
                    "organisation_id": actor["organisationId"],
                    "notification_id": notification_id,
                    "channel": "IN_APP",
                    "response_id": None,
                    "status": "SIMULATED_DELIVERED",
                    "next_retry": None,
                }
            )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REVIEW_FORM_SUBMITTED",
            "review_form",
            form_id,
            after={"version": form["version"], "form_type": form["form_type"]},
            occurred_at=business_now,
        )
        return {
            "form": form,
            "score": str(score["score"]),
            "coveredWeight": str(score["coveredWeight"]),
        }


def return_form(
    store, actor: dict, form_id: str, expected_version: int, reason: str, business_now: datetime
) -> dict:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin review return required")
    if not reason.strip():
        raise HTTPException(422, "Return reason is required")
    with store.transaction() as tables:
        form = find(tables["review_forms"], form_id)
        if not form or form["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Review form not found")
        assignment = find(tables["review_assignments"], form["assignment_id"])
        cycle = find(tables["review_cycles"], assignment["cycle_id"])
        if (
            cycle["state"] != "ACTIVE"
            or assignment["state"] == "REPLACED"
            or form["state"] != "SUBMITTED"
            or form["version"] != expected_version
        ):
            raise HTTPException(409, "Review form cannot be returned at this version")
        if any(
            row["cycle_id"] == cycle["id"] and row["employee_id"] == assignment["employee_id"]
            for row in tables["review_results"]
        ):
            raise HTTPException(409, "Approved review cannot be returned")
        if form["form_type"] == "SELF" and any(
            row["assignment_id"] == assignment["id"]
            and row["form_type"] == "MANAGER"
            and row["state"] == "SUBMITTED"
            for row in tables["review_forms"]
        ):
            raise HTTPException(409, "Manager form must be returned first")
        stamp = business_now.isoformat()
        form.setdefault("revision_history", []).append(
            {
                "version": form["version"],
                "submitted_at": form["submitted_at"],
                "responses": copy.deepcopy(
                    [row for row in tables["review_responses"] if row["form_id"] == form_id]
                ),
                "returned_by": actor["employeeId"],
                "returned_at": stamp,
                "reason": reason.strip(),
            }
        )
        form["state"] = "DRAFT"
        form["submitted_at"] = None
        form["version"] += 1
        assignment["state"] = "DRAFT" if form["form_type"] == "SELF" else "SELF_SUBMITTED"
        notification_id = str(uuid4())
        tables["notifications"].append(
            {
                "id": notification_id,
                "organisation_id": actor["organisationId"],
                "recipient_id": form["author_id"],
                "policy_id": None,
                "logical_key": f"review-return:{form_id}:{form['version']}",
                "content_ref": form_id,
                "state": "UNREAD",
                "created_at": stamp,
            }
        )
        tables["delivery_attempts"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "notification_id": notification_id,
                "channel": "IN_APP",
                "response_id": None,
                "status": "SIMULATED_DELIVERED",
                "next_retry": None,
            }
        )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REVIEW_FORM_RETURNED",
            "review_form",
            form_id,
            after={"version": form["version"], "author_id": form["author_id"]},
            reason=reason.strip(),
            occurred_at=business_now,
        )
        return form


def approve_result(
    store,
    actor: dict,
    cycle_id: str,
    employee_id: str,
    final_score: Decimal,
    rationale: str,
    business_now: datetime,
) -> dict:
    if actor["role"] != "ADMIN" or actor["employeeId"] == employee_id:
        raise HTTPException(403, "Independent Admin approval required")
    if not rationale.strip():
        raise HTTPException(422, "Approval rationale is required")
    with store.transaction() as tables:
        cycle = find(tables["review_cycles"], cycle_id)
        if not cycle or cycle["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Cycle not found")
        if (
            cycle["state"] != "ACTIVE"
            or final_score < 0
            or final_score > Decimal(str(cycle["common_scale"]))
        ):
            raise HTTPException(409, "Cycle or score is not approvable")
        assignments = [
            row
            for row in tables["review_assignments"]
            if row["cycle_id"] == cycle_id
            and row["employee_id"] == employee_id
            and row["state"] != "REPLACED"
        ]
        if not assignments:
            raise HTTPException(404, "Employee assignment not found")
        if any(
            row["employee_id"] == employee_id
            and row["cycle_id"] == cycle_id
            and row["state"] == "UNRESOLVED"
            for row in tables["review_cycle_exceptions"]
        ):
            raise HTTPException(409, "Unresolved reviewer exception")
        if any(
            row["cycle_id"] == cycle_id and row["employee_id"] == employee_id
            for row in tables["review_results"]
        ):
            raise HTTPException(409, "Result already exists")
        weights = {}
        weighted = Decimal(0)
        for assignment in assignments:
            if assignment["reviewer_id"] == employee_id:
                raise HTTPException(403, "Self review as manager denied")
            forms = [
                form for form in tables["review_forms"] if form["assignment_id"] == assignment["id"]
            ]
            if len(forms) < 2 or any(form["state"] != "SUBMITTED" for form in forms):
                raise HTTPException(409, "All self and manager forms must be submitted")
            manager_form = next(form for form in forms if form["form_type"] == "MANAGER")
            score = score_form(tables, manager_form, cycle["common_scale"])
            if score["missingRequired"] or score["coveredWeight"] != Decimal(100):
                raise HTTPException(409, "Manager score coverage must total 100")
            weight = Decimal(str(assignment["reviewer_weight"]))
            weights[assignment["id"]] = int(weight)
            weighted += score["score"] * weight / Decimal(100)
        if sum(weights.values()) != 100:
            raise HTTPException(409, "Reviewer weights must total 100")
        result = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "cycle_id": cycle_id,
            "employee_id": employee_id,
            "result_version": 1,
            "method": cycle["consolidation_method"],
            "weights_snapshot": weights,
            "consolidated_manager_score": float(
                weighted.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            ),
            "final_score": float(final_score),
            "approval_rationale": rationale.strip(),
            "approved_by": actor["employeeId"],
            "approved_at": business_now.isoformat(),
            "published_at": None,
            "supersedes_id": None,
        }
        tables["review_results"].append(result)
        tables["review_approvals"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "result_id": result["id"],
                "actor_id": actor["employeeId"],
                "decision": "APPROVED",
                "reason": rationale.strip(),
                "occurred_at": business_now.isoformat(),
            }
        )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REVIEW_RESULT_APPROVED",
            "review_result",
            result["id"],
            after={"employee_id": employee_id},
            reason="Human approval",
            occurred_at=business_now,
        )
        return result


def publish_result(store, actor: dict, result_id: str, business_now: datetime) -> dict:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin publication required")
    with store.transaction() as tables:
        result = find(tables["review_results"], result_id)
        if not result or result["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Result not found")
        if result["employee_id"] == actor["employeeId"]:
            raise HTTPException(403, "Self publication denied")
        if result.get("published_at") or not result.get("approved_at"):
            raise HTTPException(409, "Result is not ready to publish")
        result["published_at"] = business_now.isoformat()
        for assignment in tables["review_assignments"]:
            if (
                assignment["cycle_id"] == result["cycle_id"]
                and assignment["employee_id"] == result["employee_id"]
                and assignment["state"] != "REPLACED"
            ):
                assignment["state"] = "PUBLISHED"
        cycle = find(tables["review_cycles"], result["cycle_id"])
        target_ids = {
            assignment["employee_id"]
            for assignment in tables["review_assignments"]
            if assignment["cycle_id"] == cycle["id"]
        }
        published_ids = {
            row["employee_id"]
            for row in tables["review_results"]
            if row["cycle_id"] == cycle["id"] and row.get("published_at")
        }
        unresolved = any(
            row["cycle_id"] == cycle["id"] and row["state"] == "UNRESOLVED"
            for row in tables["review_cycle_exceptions"]
        )
        if target_ids <= published_ids and not unresolved:
            cycle["state"] = "COMPLETED"
        notification_id = str(uuid4())
        tables["notifications"].append(
            {
                "id": notification_id,
                "organisation_id": actor["organisationId"],
                "recipient_id": result["employee_id"],
                "policy_id": None,
                "logical_key": f"review:{result_id}:{result['employee_id']}",
                "content_ref": result_id,
                "state": "UNREAD",
                "created_at": business_now.isoformat(),
            }
        )
        tables["delivery_attempts"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "notification_id": notification_id,
                "channel": "IN_APP",
                "response_id": None,
                "status": "SIMULATED_DELIVERED",
                "next_retry": None,
            }
        )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REVIEW_RESULT_PUBLISHED",
            "review_result",
            result_id,
            after={"employee_id": result["employee_id"]},
            occurred_at=business_now,
        )
        return result


def correct_result(
    store,
    actor: dict,
    result_id: str,
    expected_version: int,
    final_score: Decimal,
    reason: str,
    business_now: datetime,
) -> dict:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin correction required")
    if not reason.strip():
        raise HTTPException(422, "Correction reason is required")
    with store.transaction() as tables:
        previous = find(tables["review_results"], result_id)
        if not previous or previous["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Result not found")
        if previous["employee_id"] == actor["employeeId"]:
            raise HTTPException(403, "Self correction denied")
        if not previous.get("published_at"):
            raise HTTPException(409, "Only published results can be corrected")
        versions = [
            row
            for row in tables["review_results"]
            if row["cycle_id"] == previous["cycle_id"]
            and row["employee_id"] == previous["employee_id"]
        ]
        latest = max(versions, key=lambda row: row["result_version"])
        if latest["id"] != result_id or latest["result_version"] != expected_version:
            raise HTTPException(409, "Result version conflict")
        cycle = find(tables["review_cycles"], previous["cycle_id"])
        if final_score < 0 or final_score > Decimal(str(cycle["common_scale"])):
            raise HTTPException(422, "Final score is outside the cycle scale")
        stamp = business_now.isoformat()
        corrected = {
            **previous,
            "id": str(uuid4()),
            "result_version": expected_version + 1,
            "final_score": float(final_score),
            "approval_rationale": reason.strip(),
            "approved_by": actor["employeeId"],
            "approved_at": stamp,
            "published_at": stamp,
            "supersedes_id": previous["id"],
            "correction_reason": reason.strip(),
        }
        tables["review_results"].append(corrected)
        tables["review_approvals"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "result_id": corrected["id"],
                "actor_id": actor["employeeId"],
                "decision": "CORRECTED",
                "reason": reason.strip(),
                "occurred_at": stamp,
            }
        )
        notification_id = str(uuid4())
        tables["notifications"].append(
            {
                "id": notification_id,
                "organisation_id": actor["organisationId"],
                "recipient_id": previous["employee_id"],
                "policy_id": None,
                "logical_key": f"review-correction:{corrected['id']}:{previous['employee_id']}",
                "content_ref": corrected["id"],
                "state": "UNREAD",
                "created_at": stamp,
            }
        )
        tables["delivery_attempts"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "notification_id": notification_id,
                "channel": "IN_APP",
                "response_id": None,
                "status": "SIMULATED_DELIVERED",
                "next_retry": None,
            }
        )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "REVIEW_RESULT_CORRECTED",
            "review_result",
            corrected["id"],
            before={"result_id": previous["id"], "final_score": previous["final_score"]},
            after={
                "result_version": corrected["result_version"],
                "final_score": corrected["final_score"],
            },
            reason=reason.strip(),
            occurred_at=business_now,
        )
        return corrected
