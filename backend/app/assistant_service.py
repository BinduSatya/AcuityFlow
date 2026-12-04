from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException

from .analytics import project_dashboard
from .services import find, require_project


def ask(
    store,
    actor: dict,
    project_id: str,
    question: str,
    business_now: datetime,
    conversation_id: str | None = None,
) -> dict:
    question = question.strip()
    if not question:
        raise HTTPException(422, "Question is required")
    with store.transaction() as tables:
        require_project(tables, actor, project_id)
        if conversation_id:
            conversation = find(tables["chat_conversations"], conversation_id)
            if (
                not conversation
                or conversation["organisation_id"] != actor["organisationId"]
                or conversation["employee_id"] != actor["employeeId"]
            ):
                raise HTTPException(404, "Conversation not found")
            if conversation["project_id"] != project_id:
                raise HTTPException(409, "Start a new conversation for another project")
        else:
            conversation = {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "employee_id": actor["employeeId"],
                "project_id": project_id,
                "created_at": business_now.isoformat(),
                "mode": "DETERMINISTIC",
            }
            tables["chat_conversations"].append(conversation)
        facts = project_dashboard(tables, actor, project_id, business_now)
        lower = question.casefold()
        citations = []
        if "risk" in lower:
            ageing_ids = set(facts["ageingTicketIds"])
            blocked = [ticket for ticket in facts["tickets"] if ticket["status"] == "BLOCKED"]
            ageing = [
                ticket
                for ticket in facts["tickets"]
                if ticket["id"] in ageing_ids and ticket["status"] != "BLOCKED"
            ]
            citations = [{"type": "ticket", "id": ticket["id"]} for ticket in blocked + ageing]
            answer = (
                f"Current project records show {len(blocked)} blocked ticket(s) and "
                f"{len(ageing)} other open ticket(s) older than 24 hours. "
                "These are delivery risk indicators from the current project records."
            )
        elif "blocked" in lower or "blocker" in lower:
            selected = [ticket for ticket in facts["tickets"] if ticket["status"] == "BLOCKED"]
            citations = [{"type": "ticket", "id": ticket["id"]} for ticket in selected]
            answer = f"{len(selected)} blocked ticket(s): " + (
                ", ".join(f"{ticket['id']} {ticket['title']}" for ticket in selected)
                if selected
                else "none in the accessible project records."
            )
        elif "completed today" in lower or "done today" in lower:
            ids = facts["completedTodayIds"]
            if actor["role"] == "CONTRIBUTOR":
                ids = [
                    ticket_id
                    for ticket_id in ids
                    if any(
                        ticket["id"] == ticket_id and actor["employeeId"] in ticket["assigneeIds"]
                        for ticket in facts["tickets"]
                    )
                ]
            citations = [{"type": "ticket", "id": ticket_id} for ticket_id in ids]
            answer = f"{len(ids)} ticket(s) completed today from dated status events: " + (
                ", ".join(ids) if ids else "none recorded."
            )
        elif "my task" in lower or "my ticket" in lower:
            selected = [
                ticket
                for ticket in facts["tickets"]
                if actor["employeeId"] in ticket["assigneeIds"] and ticket["status"] != "DONE"
            ]
            citations = [{"type": "ticket", "id": ticket["id"]} for ticket in selected]
            answer = f"{len(selected)} open assigned ticket(s): " + (
                ", ".join(f"{ticket['id']} {ticket['title']}" for ticket in selected)
                if selected
                else "none in the accessible project records."
            )
        elif "sprint" in lower or "project status" in lower:
            sprint = facts["activeSprint"]
            if sprint:
                citations = [{"type": "sprint", "id": sprint["sprintId"]}]
                answer = f"{sprint['sprintId']}: {sprint['doneTickets']} of {sprint['committedTickets']} current committed tickets are done; {sprint['blockedTickets']} blocked."
            else:
                answer = "No active sprint is recorded for this project."
        else:
            answer = "The available project records do not support a grounded answer to that question. Ask about blocked tickets, completed work today, your tasks, or sprint status."
        tables["chat_messages"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "conversation_id": conversation["id"],
                "role": "USER",
                "content": question,
                "citations": [],
                "created_at": business_now.isoformat(),
            }
        )
        tables["chat_messages"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "conversation_id": conversation["id"],
                "role": "ASSISTANT",
                "content": answer,
                "citations": citations,
                "created_at": business_now.isoformat(),
                "mode": "DETERMINISTIC",
            }
        )
        return {
            "conversationId": conversation["id"],
            "answer": answer,
            "citations": citations,
            "mode": "DETERMINISTIC",
        }
