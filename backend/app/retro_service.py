from datetime import date, datetime
from uuid import uuid4

from fastapi import HTTPException

from .evidence_service import record_evidence
from .services import find, require_project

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
        "actions": [row for row in tables["retro_actions"] if row["retro_id"] == retro_id],
    }


def team_retro_view(tables: dict, actor: dict, sprint_id: str) -> dict:
    sprint = find(tables["sprints"], sprint_id)
    if not sprint or sprint["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Sprint not found")
    require_project(tables, actor, sprint["project_id"], manage=True)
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
    return {
        "sprintId": sprint_id,
        "submittedEmployeeCount": len({row["employee_id"] for row in retros if row["employee_id"]}),
        "responses": responses,
        "actions": [row for row in tables["retro_actions"] if row["retro_id"] in included],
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
        if business_now.date() < date.fromisoformat(sprint["end_date"]):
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


def update_action(store, actor: dict, action_id: str, status: str) -> dict:
    if status not in {"TODO", "IN_PROGRESS", "DONE"}:
        raise HTTPException(422, "Invalid action status")
    with store.transaction() as tables:
        action = find(tables["retro_actions"], action_id)
        if not action or action["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Action not found")
        retro = find(tables["retrospectives"], action["retro_id"])
        sprint = find(tables["sprints"], retro["sprint_id"])
        if actor["employeeId"] != action["owner_employee_id"]:
            require_project(tables, actor, sprint["project_id"], manage=True)
        action["status"] = status
        action["completed_at"] = (
            datetime.now().astimezone().isoformat() if status == "DONE" else None
        )
        return action
