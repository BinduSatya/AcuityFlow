from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .services import find, require_project, ticket_view
from .sprint_service import sprint_facts


def project_dashboard(tables: dict, actor: dict, project_id: str, business_now: datetime) -> dict:
    project = require_project(tables, actor, project_id)
    local_day = business_now.astimezone(ZoneInfo(project["timezone"])).date()
    joins = [join for join in tables["project_tickets"] if join["project_id"] == project_id]
    by_ticket = {join["ticket_id"]: join for join in joins}
    tickets = [find(tables["tickets"], ticket_id) for ticket_id in by_ticket]
    open_tickets = [
        ticket
        for ticket in tickets
        if ticket["canonical_status"] not in {"DONE", "DROPPED", "HOLD"}
    ]
    ageing = [
        ticket
        for ticket in open_tickets
        if datetime.fromisoformat(ticket["created_at"]) < business_now - timedelta(hours=24)
    ]
    opened_today = [
        ticket
        for ticket in tickets
        if datetime.fromisoformat(ticket["created_at"])
        .astimezone(ZoneInfo(project["timezone"]))
        .date()
        == local_day
    ]
    completed_ids = set()
    for event in tables["ticket_events"]:
        if event["ticket_id"] not in by_ticket:
            continue
        if (
            datetime.fromisoformat(event["occurred_at"])
            .astimezone(ZoneInfo(project["timezone"]))
            .date()
            != local_day
        ):
            continue
        after = event.get("after") or {}
        before = event.get("before") or {}
        if (after.get("status") or after.get("canonical_status")) == "DONE" and (
            before.get("status") or before.get("canonical_status")
        ) != "DONE":
            completed_ids.add(event["ticket_id"])
    active = next(
        (
            sprint
            for sprint in tables["sprints"]
            if sprint["project_id"] == project_id and sprint["state"] == "ACTIVE"
        ),
        None,
    )
    scoped = [ticket_view(tables, ticket, by_ticket[ticket["id"]]) for ticket in tickets]
    if actor["role"] == "CONTRIBUTOR":
        scoped.sort(key=lambda item: (actor["employeeId"] not in item["assigneeIds"], item["id"]))
    else:
        scoped.sort(key=lambda item: item["id"])
    return {
        "projectId": project_id,
        "localDate": local_day.isoformat(),
        "timezone": project["timezone"],
        "ticketCount": len(tickets),
        "openCount": len(open_tickets),
        "openedTodayCount": len(opened_today),
        "completedTodayCount": len(completed_ids),
        "completedTodayIds": sorted(completed_ids),
        "ageingTicketIds": sorted(ticket["id"] for ticket in ageing),
        "activeSprint": sprint_facts(tables, active) if active else None,
        "tickets": scoped,
    }
