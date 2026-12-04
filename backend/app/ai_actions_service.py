from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException

from .audit_service import append_audit
from .evidence_service import record_evidence
from .services import find, project_ticket, require_project, ticket_view

STATUSES = {"TODO", "IN_PROGRESS", "BLOCKED", "DONE", "HOLD"}


def _editable_manual_ticket(tables: dict, actor: dict, ticket_id: str) -> tuple[dict, dict]:
    ticket, join = project_ticket(tables, actor, ticket_id)
    if ticket.get("connection_id"):
        raise HTTPException(409, "Confirmed assistant actions support manual tickets only")
    assignees = {
        row["employee_id"]
        for row in tables["ticket_assignments"]
        if row["project_ticket_id"] == join["id"] and row.get("ended_at") is None
    }
    if actor["role"] != "ADMIN" and actor["employeeId"] not in assignees:
        require_project(tables, actor, join["project_id"], manage=True)
    if any(
        row["project_ticket_id"] == join["id"]
        and row.get("removed_at") is None
        and find(tables["sprints"], row["sprint_id"])["state"] == "CLOSED"
        for row in tables["sprint_tickets"]
    ):
        raise HTTPException(409, "Closed sprint ticket requires an amendment")
    return ticket, join


def propose_ticket_status(
    store,
    actor: dict,
    ticket_id: str,
    expected_version: int,
    status: str,
    blocker_reason: str | None,
) -> dict:
    if status not in STATUSES:
        raise HTTPException(422, "Unsupported ticket status")
    if status == "BLOCKED" and not (blocker_reason or "").strip():
        raise HTTPException(422, "Blocked status needs an explanation")
    with store.transaction() as tables:
        ticket, join = _editable_manual_ticket(tables, actor, ticket_id)
        if ticket["version"] != expected_version:
            raise HTTPException(409, "Ticket version conflict")
        if ticket["canonical_status"] == status and (
            status != "BLOCKED" or ticket.get("blocker_reason") == blocker_reason
        ):
            raise HTTPException(409, "Ticket already has this state")
        now = datetime.now(UTC)
        changes = {"canonical_status": status}
        if status == "BLOCKED":
            changes["blocker_reason"] = blocker_reason.strip()
        proposal = {
            "id": str(uuid4()),
            "organisation_id": actor["organisationId"],
            "actor_employee_id": actor["employeeId"],
            "project_id": join["project_id"],
            "ticket_id": ticket_id,
            "expected_version": expected_version,
            "operation": "UPDATE_MANUAL_TICKET_STATUS",
            "changes": changes,
            "current_status": ticket["canonical_status"],
            "provider": "MANUAL",
            "consequence": "The ticket status will change in the local dataset and appear in project reports.",
            "citations": [{"type": "ticket", "id": ticket_id}],
            "status": "PENDING_CONFIRMATION",
            "created_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=15)).isoformat(),
            "confirmed_at": None,
            "dismissed_at": None,
            "result_ticket_version": None,
        }
        tables["action_proposals"].append(proposal)
        return proposal


def list_proposals(store, actor: dict) -> list[dict]:
    tables = store.snapshot()["tables"]
    return [
        row
        for row in tables["action_proposals"]
        if row["organisation_id"] == actor["organisationId"]
        and row["actor_employee_id"] == actor["employeeId"]
    ]


def confirm_proposal(store, actor: dict, proposal_id: str, business_now: datetime) -> dict:
    with store.transaction() as tables:
        proposal = find(tables["action_proposals"], proposal_id)
        if (
            not proposal
            or proposal["organisation_id"] != actor["organisationId"]
            or proposal["actor_employee_id"] != actor["employeeId"]
        ):
            raise HTTPException(404, "Action proposal not found")
        if proposal["status"] == "APPLIED":
            return {
                "status": "APPLIED",
                "proposalId": proposal_id,
                "ticket": ticket_view(
                    tables, *project_ticket(tables, actor, proposal["ticket_id"])
                ),
            }
        if proposal["status"] != "PENDING_CONFIRMATION" or datetime.fromisoformat(
            proposal["expires_at"]
        ) <= datetime.now(UTC):
            raise HTTPException(409, "Action proposal is no longer pending")
        ticket, join = _editable_manual_ticket(tables, actor, proposal["ticket_id"])
        if (
            join["project_id"] != proposal["project_id"]
            or ticket["version"] != proposal["expected_version"]
        ):
            raise HTTPException(409, "Ticket changed since action was proposed")
        before = ticket["canonical_status"]
        ticket.update(proposal["changes"])
        ticket["version"] += 1
        stamp = business_now.isoformat()
        ticket["source_updated_at"] = stamp
        event_id = str(uuid4())
        tables["ticket_events"].append(
            {
                "id": event_id,
                "organisation_id": actor["organisationId"],
                "ticket_id": ticket["id"],
                "project_ticket_id": join["id"],
                "event_type": "CONFIRMED_ASSISTANT_ACTION",
                "actor_employee_id": actor["employeeId"],
                "before": {"canonical_status": before},
                "after": proposal["changes"],
                "occurred_at": stamp,
                "ingested_at": stamp,
            }
        )
        if proposal["changes"]["canonical_status"] == "DONE" and before != "DONE":
            active_sprints = [
                row["sprint_id"]
                for row in tables["sprint_tickets"]
                if row["project_ticket_id"] == join["id"] and row.get("removed_at") is None
            ]
            for assignment in tables["ticket_assignments"]:
                if (
                    assignment["project_ticket_id"] == join["id"]
                    and assignment.get("ended_at") is None
                ):
                    record_evidence(
                        tables,
                        actor["organisationId"],
                        assignment["employee_id"],
                        join["project_id"],
                        active_sprints[-1] if active_sprints else None,
                        ticket["id"],
                        "TASK_DELIVERY",
                        datetime.fromisoformat(stamp),
                        "ticket_events",
                        event_id,
                        ticket["version"],
                        f"Ticket {ticket['id']} moved to DONE after human confirmation; impact is unverified.",
                    )
        proposal["status"] = "APPLIED"
        proposal["confirmed_at"] = stamp
        proposal["result_ticket_version"] = ticket["version"]
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "AI_ACTION_CONFIRMED",
            "ticket",
            ticket["id"],
            before={"status": before},
            after={"status": ticket["canonical_status"], "version": ticket["version"]},
            reason=f"Proposal {proposal_id} confirmed by human",
            occurred_at=business_now,
        )
        return {
            "status": "APPLIED",
            "proposalId": proposal_id,
            "ticket": ticket_view(tables, ticket, join),
        }


def dismiss_proposal(store, actor: dict, proposal_id: str) -> dict:
    with store.transaction() as tables:
        proposal = find(tables["action_proposals"], proposal_id)
        if (
            not proposal
            or proposal["organisation_id"] != actor["organisationId"]
            or proposal["actor_employee_id"] != actor["employeeId"]
        ):
            raise HTTPException(404, "Action proposal not found")
        if proposal["status"] != "PENDING_CONFIRMATION":
            raise HTTPException(409, "Action proposal is no longer pending")
        proposal["status"] = "DISMISSED"
        proposal["dismissed_at"] = datetime.now(UTC).isoformat()
        return proposal
