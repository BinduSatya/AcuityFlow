"""Demo identity, project scope, and fixture evidence for the standalone knowledge agent."""
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import HTTPException


DATA_PATH = Path(__file__).resolve().parents[1] / "instance" / "postgres_knowledge" / "snapshot.json"


def knowledge_snapshot() -> dict:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def knowledge_manifest() -> dict:
    return json.loads((DATA_PATH.parent / "manifest.json").read_text(encoding="utf-8"))


@lru_cache
def dataset() -> dict[str, Any]:
    with DATA_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)["tables"]


def demo_context() -> dict[str, Any]:
    data = dataset()
    return {
        "projects": [{"id": p["id"], "name": p["name"]} for p in data["projects"]],
        "people": [{"id": e["id"], "name": e["display_name"]} for e in data["employees"]],
    }


def authorized_project(employee_id: str, project_id: str) -> dict[str, Any]:
    data = dataset()
    employee = next((e for e in data["employees"] if e["id"] == employee_id), None)
    project = next((p for p in data["projects"] if p["id"] == project_id), None)
    if not employee or not project:
        raise HTTPException(status_code=400, detail="Choose a valid demo identity and project.")
    import psycopg
    from config import _setting
    from uuid import UUID
    with psycopg.connect(_setting("ANALYTICS_QUERY_DATABASE_URL", ""), connect_timeout=5) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SELECT set_config('acuityflow.actor',%s,true),set_config('acuityflow.organisation','org-phase2-demo',true)", (str(UUID(employee_id)),))
        allowed = conn.execute("SELECT analytics_security.project_allowed(%s)", (str(UUID(project_id)),)).fetchone()[0]
    if not allowed:
        raise HTTPException(status_code=403, detail="This user has no current database permission for the project.")
    from services.demo_identity import get_demo_profile
    profile = get_demo_profile(employee_id)
    role = "ADMIN" if profile and profile.get("app_role") == "ADMIN" else "CONTRIBUTOR"
    if role != "ADMIN":
        matching = next((
            row for row in data["project_memberships"]
            if row["employee_id"] == employee_id and row["project_id"] == project_id and row.get("valid_to") is None
        ), None)
        if matching:
            role = "MANAGER" if matching["project_role"] == "MANAGER" else "CONTRIBUTOR"
    return {"employee": employee, "project": project, "project_role": role}


def guard_contributor_query(employee_id: str, project_role: str, query: str) -> None:
    """Prevent a contributor-scoped search from being used to infer another person's records."""
    if project_role != "CONTRIBUTOR":
        return
    data = dataset()
    query_words = set(re.findall(r"[a-z0-9]+", query.casefold()))
    work_intent = bool(query_words.intersection({
        "work", "worked", "contribution", "contributions", "contribute", "contributed",
        "deliver", "delivered", "ticket", "tickets", "assigned", "assignment", "completed",
        "complete", "performance", "doing", "handled", "owned",
    }))
    if not work_intent:
        return
    for employee in data["employees"]:
        if employee["id"] == employee_id:
            continue
        name_parts = employee["display_name"].casefold().split()
        # A unique full name, first/last name, or employee ID is an explicit target.
        full_name = employee["display_name"].casefold()
        if (
            full_name in query.casefold()
            or any(part in query_words for part in name_parts)
            or employee["id"].casefold() in query.casefold()
        ):
            raise HTTPException(
                status_code=403,
                detail="This contributor demo identity can search only its own assigned ticket evidence. Select a manager identity to review another person's work.",
            )


def project_documents(project_id: str) -> list[dict[str, Any]]:
    """Return delivery-only fixture evidence; credentials, sessions, reviews, and appraisals are excluded."""
    data = dataset()
    projects = {p["id"]: p for p in data["projects"]}
    employees = {e["id"]: e["display_name"] for e in data["employees"]}
    sprints = {s["id"]: s for s in data["sprints"]}
    tickets = {t["id"]: t for t in data["tickets"]}
    prs = {p["id"]: p for p in data["pull_requests"]}
    pr_by_ticket: dict[str, list[dict[str, Any]]] = {}
    for link in data["ticket_pr_links"]:
        pr_by_ticket.setdefault(link["ticket_id"], []).append(prs[link["pr_id"]])
    assignments: dict[str, list[str]] = {}
    for assignment in data["ticket_assignments"]:
        if assignment.get("ended_at") is None:
            assignments.setdefault(assignment["project_ticket_id"], []).append(assignment["employee_id"])
    sprint_map: dict[str, list[str]] = {}
    for member in data["sprint_tickets"]:
        if member.get("removed_at") is None:
            sprint_map.setdefault(member["project_ticket_id"], []).append(member["sprint_id"])
    project_ticket_map = {
        row["id"]: row for row in data["project_tickets"] if row["project_id"] == project_id
    }
    documents: list[dict[str, Any]] = []

    for project_ticket_id, pt in project_ticket_map.items():
        ticket = tickets.get(pt["ticket_id"])
        if not ticket:
            continue
        person_ids = assignments.get(project_ticket_id, [])
        sprint_ids = sprint_map.get(project_ticket_id, [])
        comments = [c for c in data["ticket_comments"] if c["ticket_id"] == ticket["id"]]
        events = [e for e in data["ticket_events"] if e.get("project_ticket_id") == project_ticket_id]
        dependencies = [
            dep for dep in data["ticket_dependencies"]
            if dep["from_ticket_id"] == ticket["id"] or dep["to_ticket_id"] == ticket["id"]
        ]
        related = []
        for dep in dependencies:
            other_id = dep["to_ticket_id"] if dep["from_ticket_id"] == ticket["id"] else dep["from_ticket_id"]
            other = tickets.get(other_id, {})
            relation = dep["relation"]
            if dep["from_ticket_id"] != ticket["id"]:
                relation = {"BLOCKED_BY": "BLOCKS", "DEPENDS_ON": "DEPENDENCY_OF"}.get(relation, relation)
            related.append(f"{relation}: {other.get('external_key', other_id)} {other.get('title', '')}".strip())
        project = projects[project_id]
        external = ticket.get("external_key") or ticket["id"]
        lines = [
            f"Ticket {external}: {ticket['title']}",
            f"Project: {project['name']} ({project_id}; provider {project['provider_type']})",
            f"Status: {ticket.get('canonical_status') or 'not recorded'}; severity: {ticket.get('severity') or 'not recorded'}",
            f"Blocker reason: {ticket.get('blocker_reason') or 'not recorded'}",
            f"Description: {ticket.get('description') or 'No description recorded.'}",
            "Assignees: " + (", ".join(employees.get(pid, pid) for pid in person_ids) if person_ids else "Unassigned"),
            "Sprints: " + (", ".join(sprints[sid]["name"] for sid in sprint_ids if sid in sprints) if sprint_ids else "No sprint association"),
            "Dependencies: " + ("; ".join(related) if related else "None recorded"),
            "Comments: " + ("; ".join(c["body"] for c in comments) if comments else "None recorded"),
        ]
        for event in sorted(events, key=lambda item: item.get("occurred_at") or ""):
            actor_id = event.get("actor_employee_id")
            actor = f"{employees.get(actor_id, 'Unknown actor')} ({actor_id})" if actor_id else "Unknown actor"
            before = json.dumps(event.get("before"), ensure_ascii=False, sort_keys=True)
            after = json.dumps(event.get("after"), ensure_ascii=False, sort_keys=True)
            lines.append(
                f"Event {event['id']} — {event['event_type']} by {actor} at {event['occurred_at']}; "
                f"before: {before}; after: {after}."
            )
        for pr in pr_by_ticket.get(ticket["id"], []):
            lines.append(f"Linked PR {pr['external_pr_id']}: {pr['state']}, {pr['files_changed']} files changed, {pr['lines_added']} additions, {pr['lines_deleted']} deletions.")
        docs = [{
            "document_id": f"ticket-{project_ticket_id}",
            "project_id": project_id,
            "document_type": "ticket",
            "ticket_id": ticket["id"],
            "project_ticket_id": project_ticket_id,
            "external_key": external,
            "assignee_ids": person_ids,
            "sprint_ids": sprint_ids,
            "source_url": ticket.get("source_url"),
            "text": "\n".join(lines),
        }]
        documents.extend(docs)

    project = projects[project_id]
    documents.append({
        "document_id": f"project-{project_id}", "project_id": project_id, "document_type": "project",
        "external_key": project["name"], "source_url": None,
        "text": f"Project: {project['name']}\nProvider: {project['provider_type']}\nTimezone: {project['timezone']}\nStatus: {project['status']}.",
    })
    for sprint in data["sprints"]:
        if sprint["project_id"] == project_id:
            docs = [
                row for row in data["sprint_tickets"]
                if row["sprint_id"] == sprint["id"] and row.get("removed_at") is None
            ]
            document_text = [f"Sprint: {sprint['name']}\nState: {sprint['state']}\nDates: {sprint['start_date']} through {sprint['end_date']}."]
            for row in docs:
                pt = project_ticket_map.get(row["project_ticket_id"])
                ticket = tickets.get(pt["ticket_id"]) if pt else None
                if ticket:
                    document_text.append(f"{ticket.get('external_key')}: {ticket['title']} — outcome: {row.get('outcome') or 'not recorded'}; remaining minutes: {row.get('remaining_minutes')}.")
            documents.append({
                "document_id": f"sprint-{sprint['id']}", "project_id": project_id, "document_type": "sprint",
                "external_key": sprint["name"], "source_url": None, "sprint_ids": [sprint["id"]],
                "text": "\n".join(document_text),
            })
    for policy in data["project_policy_versions"]:
        if policy["project_id"] == project_id:
            documents.append({
                "document_id": f"policy-{policy['id']}", "project_id": project_id, "document_type": "policy",
                "external_key": f"{project['name']} policy v{policy['version']}", "source_url": None,
                "text": (
                    f"Project policy for {project['name']} (version {policy['version']}, effective {policy['effective_from']}).\n"
                    f"Worklog required: {policy['worklog_required']}. Work minutes per day: {policy['work_minutes_per_day']}.\n"
                    f"Overhead rules: {json.dumps(policy['overhead_rules'])}. Closure rules: {json.dumps(policy['closure_rules'])}."
                ),
            })
    return documents


def search_fixture(project_id: str, query: str, limit: int = 6, assignee_scope: str = "") -> list[dict[str, Any]]:
    words = {w.lower() for w in re.findall(r"[\w#-]+", query) if len(w) > 1}
    docs = [
        doc for doc in project_documents(project_id)
        if not assignee_scope or doc["document_type"] != "ticket" or assignee_scope in doc.get("assignee_ids", [])
    ]
    ranked = []
    for doc in docs:
        body = (doc.get("text", "") + " " + doc.get("external_key", "")).lower()
        score = sum(1 for word in words if word in body)
        if score:
            ranked.append((score, doc))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [doc for _, doc in ranked[:limit]]


def document_by_id(project_id: str, document_id: str, assignee_scope: str = "") -> dict[str, Any] | None:
    doc = next((doc for doc in project_documents(project_id) if doc["document_id"] == document_id), None)
    if doc and assignee_scope and doc["document_type"] == "ticket" and assignee_scope not in doc.get("assignee_ids", []):
        return None
    return doc


def list_documents(project_id: str, assignee_id: str = "", sprint_id: str = "", assignee_scope: str = "") -> list[dict[str, Any]]:
    if assignee_scope and assignee_id and assignee_id != assignee_scope:
        return []
    if assignee_scope:
        assignee_id = assignee_scope
    if assignee_id and not any(
        m["project_id"] == project_id and m["employee_id"] == assignee_id
        for m in dataset()["project_memberships"]
    ):
        return []
    if sprint_id and not any(s["id"] == sprint_id and s["project_id"] == project_id for s in dataset()["sprints"]):
        return []
    return [
        doc for doc in project_documents(project_id)
        if doc["document_type"] == "ticket"
        and (not assignee_id or assignee_id in doc.get("assignee_ids", []))
        and (not sprint_id or sprint_id in doc.get("sprint_ids", []))
    ]
