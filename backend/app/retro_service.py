from datetime import date, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .audit_service import append_audit
from .evidence_service import record_evidence
from .services import active_project_grant, find, require_project
from .sprint_service import sprint_facts, sprint_rows

QUESTIONS = {
    "achievements",
    "learning",
    "went_well",
    "blockers",
    "unclosed_reasons",
    "bugs",
    "prior_bugs",
    "improvements",
    "next_goals",
    "non_ticket_work",
    "private_reflection",
}


def retro_access(tables: dict, actor: dict, retro_id: str) -> tuple[dict, dict]:
    retro = find(tables["retrospectives"], retro_id)
    if not retro or retro["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Retrospective not found")
    sprint = find(tables["sprints"], retro["sprint_id"])
    if retro["employee_id"] != actor["employeeId"]:
        require_project(tables, actor, sprint["project_id"], manage=True)
        if retro["state"] == "DRAFT":
            raise HTTPException(404, "Retrospective not found")
    return retro, sprint


def retro_view(tables: dict, actor: dict, retro_id: str) -> dict:
    retro, _ = retro_access(tables, actor, retro_id)
    own = retro["employee_id"] == actor["employeeId"]
    return {
        "retro": retro,
        "responses": [
            row
            for row in tables["retro_responses"]
            if row["retro_id"] == retro_id and (own or row["visibility"] == "MANAGER_SHARED")
        ],
        "actions": [
            {"version": 1, **row} for row in tables["retro_actions"] if row["retro_id"] == retro_id
        ],
    }


def team_retro_view(tables: dict, actor: dict, sprint_id: str) -> dict:
    sprint = find(tables["sprints"], sprint_id)
    if not sprint or sprint["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Sprint not found")
    project = require_project(tables, actor, sprint["project_id"], manage=True)
    retros = [
        row
        for row in tables["retrospectives"]
        if row["sprint_id"] == sprint_id and row["state"] in {"SUBMITTED", "LOCKED"}
    ]
    included = {row["id"]: row for row in retros}
    responses = [
        {
            "id": row["id"],
            "retroId": row["retro_id"],
            "employeeId": included[row["retro_id"]]["employee_id"],
            "question": row["question_key"],
            "text": row["response_text"],
        }
        for row in tables["retro_responses"]
        if row["retro_id"] in included
        and row["question_key"] != "private_reflection"
        and (
            row["visibility"] == "MANAGER_SHARED"
            or (row["visibility"] == "TEAM" and included[row["retro_id"]]["employee_id"] is None)
        )
    ]
    zone = ZoneInfo(project["timezone"])
    start = datetime.combine(date.fromisoformat(sprint["start_date"]), time.min, zone)
    end = datetime.combine(
        date.fromisoformat(sprint["end_date"]) + timedelta(days=1), time.min, zone
    )
    submitted = {row["employee_id"] for row in retros if row["employee_id"]}
    expected = submitted | {
        grant["employee_id"]
        for grant in tables["project_memberships"]
        if grant["project_id"] == project["id"]
        and grant["organisation_id"] == actor["organisationId"]
        and datetime.fromisoformat(grant["valid_from"]) < end
        and (not grant.get("valid_to") or start < datetime.fromisoformat(grant["valid_to"]))
    }
    facts = sprint_facts(tables, sprint)
    rows = sprint_rows(tables, sprint_id)
    closed = sprint["state"] == "CLOSED"
    spillovers = [member for member, _, _ in rows if member.get("outcome") == "SPILLOVER"]
    dropped_or_held = sum(
        (member.get("outcome") if closed else ticket["canonical_status"]) in {"DROPPED", "HOLD"}
        for member, _, ticket in rows
    )
    estimates = [member.get("current_estimate_minutes") for member, _, _ in rows]
    return {
        "sprintId": sprint_id,
        "submittedEmployeeCount": len(submitted),
        "expectedEmployeeCount": len(expected),
        "missingEmployeeCount": len(expected - submitted),
        "outcomes": {
            "totalTickets": facts["committedTickets"],
            "closedTickets": facts["doneTickets"],
            "completionPct": facts["completionPct"],
            "burnedMinutes": facts["burnedMinutes"],
            "estimatedMinutes": sum(estimates) if None not in estimates else None,
            "droppedOrHeldTickets": dropped_or_held,
            "spilloverTickets": len(spillovers) if closed else None,
            "missingSpilloverReasons": (
                sum(not (member.get("spillover_reason") or "").strip() for member in spillovers)
                if closed
                else None
            ),
        },
        "responses": responses,
        "actions": [
            {"version": 1, **row} for row in tables["retro_actions"] if row["retro_id"] in included
        ],
    }


def create_retro(store, actor: dict, sprint_id: str) -> dict:
    with store.transaction() as tables:
        sprint = find(tables["sprints"], sprint_id)
        if not sprint or sprint["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Sprint not found")
        require_project(tables, actor, sprint["project_id"])
        if sprint["state"] not in {"ACTIVE", "ENDED_AWAITING_CLOSURE"}:
            raise HTTPException(409, "Sprint is not open for retrospectives")
        existing = next(
            (
                row
                for row in tables["retrospectives"]
                if row["sprint_id"] == sprint_id and row["employee_id"] == actor["employeeId"]
            ),
            None,
        )
        if existing:
            raise HTTPException(409, "Retrospective already exists")
        row = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "sprint_id": sprint_id,
            "employee_id": actor["employeeId"],
            "state": "DRAFT",
            "submitted_at": None,
            "version": 1,
            "approved_by": None,
        }
        tables["retrospectives"].append(row)
        return row


def save_retro_response(
    store, actor: dict, retro_id: str, version: int, question_key: str, text: str, visibility: str
) -> dict:
    if question_key not in QUESTIONS or visibility not in {"PRIVATE", "MANAGER_SHARED"}:
        raise HTTPException(422, "Invalid retro field or visibility")
    with store.transaction() as tables:
        retro, sprint = retro_access(tables, actor, retro_id)
        if (
            retro["employee_id"] != actor["employeeId"]
            or retro["state"] != "DRAFT"
            or retro["version"] != version
            or sprint["state"] == "CLOSED"
        ):
            raise HTTPException(409, "Retrospective is not editable")
        response = next(
            (
                row
                for row in tables["retro_responses"]
                if row["retro_id"] == retro_id and row["question_key"] == question_key
            ),
            None,
        )
        if response:
            response.update(
                {
                    "response_text": text,
                    "visibility": visibility,
                    "version": response["version"] + 1,
                }
            )
        else:
            response = {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "retro_id": retro_id,
                "question_key": question_key,
                "response_text": text,
                "visibility": visibility,
                "version": 1,
            }
            tables["retro_responses"].append(response)
        retro["version"] += 1
        return {"retroVersion": retro["version"], "response": response}


def submit_retro(store, actor: dict, retro_id: str, version: int, business_now: datetime) -> dict:
    with store.transaction() as tables:
        retro, sprint = retro_access(tables, actor, retro_id)
        if (
            retro["employee_id"] != actor["employeeId"]
            or retro["state"] != "DRAFT"
            or retro["version"] != version
            or sprint["state"] == "CLOSED"
        ):
            raise HTTPException(409, "Retrospective state or version conflict")
        project = find(tables["projects"], sprint["project_id"])
        if business_now.astimezone(ZoneInfo(project["timezone"])).date() < date.fromisoformat(
            sprint["end_date"]
        ):
            raise HTTPException(409, "Sprint end date has not arrived")
        responses = [row for row in tables["retro_responses"] if row["retro_id"] == retro_id]
        if not any(
            row["question_key"] == "achievements" and row["response_text"].strip()
            for row in responses
        ):
            raise HTTPException(422, "Achievements response required")
        retro["state"] = "SUBMITTED"
        retro["submitted_at"] = business_now.isoformat()
        retro["version"] += 1
        for response in responses:
            if (
                response["visibility"] == "MANAGER_SHARED"
                and response["question_key"] in {"achievements", "learning", "non_ticket_work"}
                and response["response_text"].strip()
            ):
                record_evidence(
                    tables,
                    actor["organisationId"],
                    actor["employeeId"],
                    sprint["project_id"],
                    sprint["id"],
                    None,
                    "RETROSPECTIVE",
                    business_now,
                    "retro_responses",
                    response["id"],
                    response["version"],
                    response["response_text"],
                    "EMPLOYEE_CONFIRMED",
                )
        return retro


def create_action(
    store,
    actor: dict,
    retro_id: str,
    title: str,
    owner_employee_id: str,
    due_date: date,
    business_now: datetime,
) -> dict:
    if not title.strip():
        raise HTTPException(422, "Action title is required")
    with store.transaction() as tables:
        retro, sprint = retro_access(tables, actor, retro_id)
        project = require_project(tables, actor, sprint["project_id"], manage=True)
        if retro["state"] not in {"SUBMITTED", "LOCKED"}:
            raise HTTPException(409, "Submit the retrospective before assigning actions")
        owner = find(tables["employees"], owner_employee_id)
        if (
            not owner
            or owner["organisation_id"] != project["organisation_id"]
            or owner["status"] != "ACTIVE"
            or not any(
                grant["employee_id"] == owner_employee_id
                and grant["organisation_id"] == project["organisation_id"]
                and grant["project_id"] == project["id"]
                and active_project_grant(grant)
                for grant in tables["project_memberships"]
            )
        ):
            raise HTTPException(422, "Choose an active project member as the action owner")
        action = {
            "id": str(uuid4()),
            "organisation_id": project["organisation_id"],
            "retro_id": retro_id,
            "owner_employee_id": owner_employee_id,
            "title": title.strip(),
            "due_date": due_date.isoformat(),
            "status": "TODO",
            "version": 1,
            "completed_at": None,
        }
        tables["retro_actions"].append(action)
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "RETRO_ACTION_CREATED",
            "retro_action",
            action["id"],
            after=action.copy(),
            occurred_at=business_now,
        )
        return action


def accessible_action(tables: dict, actor: dict, action_id: str) -> dict:
    action = find(tables["retro_actions"], action_id)
    if not action or action["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Action not found")
    retro = find(tables["retrospectives"], action["retro_id"])
    sprint = find(tables["sprints"], retro["sprint_id"])
    if actor["employeeId"] != action["owner_employee_id"]:
        require_project(tables, actor, sprint["project_id"], manage=True)
    return action


def action_history(tables: dict, actor: dict, action_id: str) -> list[dict]:
    accessible_action(tables, actor, action_id)
    return [
        event
        for event in tables["audit_events"]
        if event["organisation_id"] == actor["organisationId"]
        and event["entity_type"] == "retro_action"
        and event["entity_id"] == action_id
    ]


def update_action(
    store, actor: dict, action_id: str, status: str, version: int | None, business_now: datetime
) -> dict:
    with store.transaction() as tables:
        action = accessible_action(tables, actor, action_id)
        current_version = action.get("version", 1)
        if version is None and status != "DONE":
            raise HTTPException(422, "Current action version is required")
        if version is not None and version != current_version:
            raise HTTPException(409, "Action version conflict")
        if action["status"] == status:
            return {**action, "version": current_version}
        before = {
            "status": action["status"],
            "version": current_version,
            "completed_at": action.get("completed_at"),
        }
        action["status"] = status
        action["version"] = current_version + 1
        action["completed_at"] = business_now.isoformat() if status == "DONE" else None
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "RETRO_ACTION_UPDATED",
            "retro_action",
            action_id,
            before=before,
            after={key: action[key] for key in before},
            occurred_at=business_now,
        )
        return action
