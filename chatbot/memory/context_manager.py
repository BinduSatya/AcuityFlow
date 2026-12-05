"""Application-owned conversational state, separate from AgentCore raw events."""
import re
from typing import Any

from fastapi import HTTPException

from services.demo_identity import legacy_employee_id
from services.knowledge_context import authorized_project, dataset


STATE_VERSION = 1


def empty_state() -> dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "active_context": {
            "project_ids": [], "employee_ids": [], "sprint_ids": [],
            "ticket_ids": [], "intent": None,
        },
        "previous_agent": None,
        "pending_clarification": None,
        "last_response_source_ids": [],
    }


def _mentioned(text: str, candidate: str) -> bool:
    if not candidate:
        return False
    return re.search(rf"(?<![\w-]){re.escape(candidate)}(?![\w-])", text, re.IGNORECASE) is not None


def _intent_from_query(query: str) -> str | None:
    q = query.casefold()
    patterns = (
        ("structured_analytics", ("how many", "count", "metrics", "compare", "trend", "average", "total", "percentage")),
        ("employee_contribution_summary", ("contribution", "contributions", "what did", "work on", "worked on")),
        ("blocker_analysis", ("blocker", "blocked", "blocking", "dependency", "dependencies")),
        ("sprint_summary", ("sprint summary", "summarize sprint", "sprint recap")),
        ("ticket_explanation", ("ticket", "issue", "acceptance criteria", "requirements")),
        ("capability_inquiry", ("can you", "what can", "capabilit", "support")),
        ("domain_concept_explanation", ("what is", "explain", "define")),
    )
    for intent, phrases in patterns:
        if any(phrase in q for phrase in phrases):
            if intent == "domain_concept_explanation" and re.search(
                r"\b(it|its|that|those|them|there|same|also|again|continue|what about)\b", q
            ):
                return None
            return intent
    return None


def _validated_entities(query: str, profile: dict[str, Any]) -> dict[str, list[str]]:
    """Resolve only exact known fixture IDs/keys/names inside the selected user's scope."""
    data = dataset()
    legacy_id = legacy_employee_id(profile)
    projects = {row["id"]: row for row in data["projects"]}
    employees = {row["id"]: row for row in data["employees"]}
    tickets = {row["id"]: row for row in data["tickets"]}
    project_tickets = data["project_tickets"]
    sprints = {row["id"]: row for row in data["sprints"]}

    allowed_projects: set[str] = set()
    for project_id in projects:
        if legacy_id:
            try:
                authorized_project(legacy_id, project_id)
                allowed_projects.add(project_id)
            except HTTPException:
                continue

    result = {"project_ids": [], "employee_ids": [], "sprint_ids": [], "ticket_ids": []}
    for project_id, project in projects.items():
        if project_id in allowed_projects and any(
            _mentioned(query, token) for token in (project_id, project.get("name", ""))
        ):
            result["project_ids"].append(project_id)

    # Employee entities are included only for the selected person's own mapped identity.
    if legacy_id and legacy_id in employees:
        employee = employees[legacy_id]
        if _mentioned(query, legacy_id) or _mentioned(query, employee.get("display_name", "")):
            result["employee_ids"].append(legacy_id)

    for sprint_id, sprint in sprints.items():
        if sprint.get("project_id") in allowed_projects and any(
            _mentioned(query, token) for token in (sprint_id, sprint.get("name", ""))
        ):
            result["sprint_ids"].append(sprint_id)
            result["project_ids"].append(sprint["project_id"])

    for link in project_tickets:
        project_id = link["project_id"]
        ticket = tickets.get(link["ticket_id"])
        if project_id not in allowed_projects or not ticket:
            continue
        tokens = (ticket.get("id", ""), ticket.get("external_key", ""), link.get("id", ""))
        if any(_mentioned(query, token) for token in tokens):
            result["ticket_ids"].append(ticket["id"])
            result["project_ids"].append(project_id)

    return {key: sorted(set(value)) for key, value in result.items()}


def update_state(
    previous: dict[str, Any] | None,
    query: str,
    profile: dict[str, Any],
    agent_result: Any,
    *,
    previous_agent: str = "conversation_agent",
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Apply validated entity references plus fields from the agent that actually ran."""
    state = empty_state()
    if previous:
        state.update({key: value for key, value in previous.items() if key in state})
        state["active_context"] = {**empty_state()["active_context"], **previous.get("active_context", {})}

    found = _validated_entities(query, profile)
    active = state["active_context"]
    # Discard old dataset IDs after a KB/database cutover.
    current = dataset()
    valid = {"project_ids": {row["id"] for row in current["projects"]},
             "employee_ids": {row["id"] for row in current["employees"]},
             "sprint_ids": {row["id"] for row in current["sprints"]},
             "ticket_ids": {row["id"] for row in current["tickets"]}}
    for key, ids in valid.items():
        active[key] = [value for value in active.get(key, []) if value in ids]
    intent = _intent_from_query(query)
    previous_intent = active.get("intent")
    continuation = re.search(r"\b(it|its|that|those|them|there|same|also|again|continue|what about)\b", query, re.IGNORECASE)
    if intent and previous_intent and intent != previous_intent and not continuation:
        for key in ("project_ids", "employee_ids", "sprint_ids", "ticket_ids"):
            active[key] = []
        state["pending_clarification"] = None
    if intent:
        active["intent"] = intent
    for key, values in found.items():
        if values:
            active[key] = values

    # These describe the successful, concrete execution, not model-proposed routing.
    state["previous_agent"] = previous_agent
    missing = getattr(agent_result, "missing_information", None) or []
    state["pending_clarification"] = missing[0] if missing else None
    # Source IDs are passed only from sources returned by an actually executed
    # knowledge-agent call; never accept them from user text or model output.
    state["last_response_source_ids"] = sorted(set(source_ids or []))
    return state


