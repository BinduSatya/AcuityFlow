"""Role-scoped active sprint review, daily summary and sprint questions.

Admins see every active project, managers the projects they manage, employees the
projects they work in. Employees see every ticket of their sprints in the consolidated
list, but progress, effort, member summaries and attention flags only for their own work.
"""

import re
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Request
from pydantic import BaseModel, StringConstraints

from .relational_sprint_operations import manages_project, metrics, visible_tickets
from .relational_work import project_scope, router, rows, secured
from .sprint_sheet import ideal_series, sheet_status, ticket_category, ticket_rows

STALE_AFTER = timedelta(days=2)
FINISHED = {"done", "cancelled"}
FLAG_LABELS = {
    "blocked": "Blocked",
    "delayed": "Delayed",
    "over_estimate": "Burned more than estimated",
    "stale": "No update in two days",
}


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    project_id: UUID | None = None


def ticket_flags(ticket, now, today, ended):
    """Attention flags shared by the dashboard, questions and the daily summary."""
    if ticket["status"] in FINISHED:
        return []
    labels = {v.casefold() for v in ticket.get("github_labels") or []}
    estimated = ticket.get("current_estimate_minutes") or 0
    burned = ticket.get("actual_minutes") or 0
    last = ticket.get("last_update")
    flags = []
    if ticket.get("blocked") or "blocked" in labels:
        flags.append("blocked")
    if ended or (ticket.get("due_date") and ticket["due_date"] < today):
        flags.append("delayed")
    if estimated and burned > estimated:
        flags.append("over_estimate")
    if last and last < now - STALE_AFTER:
        flags.append("stale")
    return flags


def _when(value, kind):
    """Snapshot items are JSON, so dates and times may arrive as ISO strings."""
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value)
        return parsed.date() if kind is date else parsed
    return value


def describe(ticket, names, now, today, ended):
    owners = [names.get(str(v), "Unknown member") for v in ticket.get("assignee_ids") or []]
    for person in ticket.get("github_effort") or []:
        name = names.get(str(person.get("user_id"))) or person.get("login") or person.get("label")
        if name and name not in owners:
            owners.append(name)
    estimated = ticket.get("current_estimate_minutes") or 0
    burned = ticket.get("actual_minutes") or 0
    entry = {
        "item_id": ticket["item_id"],
        "title": ticket["title"],
        "status": ticket["status"],
        "sheet_status": sheet_status(ticket, ended),
        "category": ticket_category(ticket),
        "owners": owners,
        "github_issue_number": ticket.get("github_issue_number"),
        "github_repository": ticket.get("github_repository"),
        "github_labels": ticket.get("github_labels") or [],
        "last_update": _when(
            ticket.get("provider_updated_at") or ticket.get("ticket_updated_at"), datetime
        ),
        "estimated_minutes": estimated,
        "burned_minutes": burned,
        "remaining_minutes": max(0, estimated - burned)
        if ticket.get("github_effort")
        else ticket.get("remaining_minutes"),
        "progress_percent": round(min(burned / estimated, 9.99) * 100) if estimated else None,
        "blocked": bool(ticket.get("blocked")),
        "due_date": _when(ticket.get("due_date"), date),
        "github_effort": ticket.get("github_effort"),
        "current_estimate_minutes": estimated,
        "actual_minutes": burned,
        "assignee_ids": ticket.get("assignee_ids") or [],
        "actual_by_user": ticket.get("actual_by_user") or {},
        "included": True,
    }
    entry["flags"] = ticket_flags(entry, now, today, ended)
    return entry


def member_summaries(tickets, names):
    summaries = {}
    for line in ticket_rows(tickets, names):
        key = str(line["user_id"] or line["owner"])
        ticket = next(t for t in tickets if t["item_id"] == line["item_id"])
        member = summaries.setdefault(
            key,
            {
                "id": key,
                "name": line["owner"],
                "ticket_count": 0,
                "completed_count": 0,
                "open_count": 0,
                "blocked_count": 0,
                "stale_count": 0,
                "attention_count": 0,
                "estimated_minutes": 0,
                "burned_minutes": 0,
            },
        )
        member["ticket_count"] += 1
        member["completed_count"] += ticket["status"] == "done"
        member["open_count"] += ticket["status"] not in FINISHED
        member["blocked_count"] += "blocked" in ticket["flags"]
        member["stale_count"] += "stale" in ticket["flags"]
        member["attention_count"] += bool(ticket["flags"])
        member["estimated_minutes"] += line["estimated_minutes"] or 0
        member["burned_minutes"] += line["burned_minutes"] or 0
    return sorted(summaries.values(), key=lambda v: v["name"].casefold())


def visible_projects(conn, actor, project_id=None):
    if project_id:
        project_scope(conn, actor, project_id)
    return rows(
        conn,
        """
        SELECT p.* FROM people.projects p WHERE p.organisation_id=%s
        AND (%s::uuid IS NULL OR p.id=%s) AND p.status='active'
        AND (%s OR EXISTS (SELECT FROM people.memberships m WHERE m.project_id=p.id
            AND m.user_id=%s AND tstzrange(m.valid_from,m.valid_to,'[)') @> now()))
        ORDER BY p.name,p.id
    """,
        (actor.organisation_id, project_id, project_id, "ADMIN" in actor.roles, actor.user_id),
    )


def sprint_block(conn, actor, project, sprint, now):
    details = metrics(conn, sprint, project)
    manager = manages_project(conn, actor, project["id"])
    today = now.astimezone(ZoneInfo(project["timezone"])).date()
    ended = today > sprint["end_date"]
    names = {str(v["user_id"]): v["display_name"] for v in details["capacity"]}
    included = [v for v in details["items"] if v["included"]]
    own = visible_tickets(included, actor, manager)
    own_ids = {v["item_id"] for v in own}
    tickets = [describe(v, names, now, today, ended) for v in own]
    consolidated = []
    for item in included:
        entry = describe(item, names, now, today, ended)
        mine = item["item_id"] in own_ids
        if not manager and not mine:
            # Other people's tickets are listed, but not their effort, flags or owners' hours.
            entry = {
                k: entry[k]
                for k in (
                    "item_id",
                    "title",
                    "status",
                    "sheet_status",
                    "category",
                    "owners",
                    "github_issue_number",
                    "github_repository",
                    "last_update",
                )
            }
        consolidated.append(entry | {"mine": mine})
    sheet = details["sheet"]
    members = [v for v in sheet["members"] if manager or str(v["user_id"]) == str(actor.user_id)]
    available = sum(v["available_minutes"] for v in members)
    burned = sum(v["burned_minutes"] for v in tickets)
    ideal = ideal_series(details["schedule"], available).get(
        min(today, sprint["end_date"]).isoformat()
    )
    return {
        "project_id": project["id"],
        "project_name": project["name"],
        "sprint_id": sprint["id"],
        "sprint_name": sprint["name"],
        "start_date": sprint["start_date"],
        "end_date": sprint["end_date"],
        "business_date": today,
        "scope": "project" if manager else "own",
        "consolidated": consolidated,
        "tickets": tickets,
        "members": member_summaries(tickets, names),
        "attention": [v for v in tickets if v["flags"]],
        "burndown": {
            "available_minutes": available,
            "estimated_minutes": sum(v["estimated_minutes"] for v in tickets),
            "burned_minutes": burned,
            "ideal_remaining_minutes": ideal,
            "actual_remaining_minutes": max(0, available - burned),
        },
    }


def progress(conn, actor, project_id=None, now=None):
    now = now or datetime.now(UTC)
    output = []
    for project in visible_projects(conn, actor, project_id):
        for sprint in rows(
            conn,
            "SELECT * FROM work.sprints WHERE project_id=%s AND state='active' ORDER BY start_date,id",
            (project["id"],),
        ):
            output.append(sprint_block(conn, actor, project, sprint, now))
    return output


def hours(minutes):
    return "—" if minutes is None else f"{minutes / 60:.1f} h"


def render_summary(block, limit=15):
    """Plain-text daily sprint report; used in the app, in Teams and in email."""
    tickets = block["tickets"]
    done = sum(v["status"] == "done" for v in tickets)
    burn = block["burndown"]
    lines = [
        f"{block['project_name']} – {block['sprint_name']} – {block['business_date']}",
        f"Tickets: {done} of {len(tickets)} complete.",
        (
            f"Hours: {hours(burn['burned_minutes'])} burned of "
            f"{hours(burn['estimated_minutes'])} estimated; "
            f"{hours(burn['available_minutes'])} available this sprint."
        ),
    ]
    if burn.get("ideal_remaining_minutes") is not None:
        gap = burn["actual_remaining_minutes"] - burn["ideal_remaining_minutes"]
        state = "behind" if gap > 0 else "ahead of"
        lines.append(
            f"Burndown: {hours(burn['actual_remaining_minutes'])} remaining against an ideal of "
            f"{hours(burn['ideal_remaining_minutes'])} ({hours(abs(gap))} {state} plan)."
        )
    if block["members"]:
        lines.append("")
        lines.append("Team members:")
        lines.extend(
            f"- {m['name']}: {m['completed_count']}/{m['ticket_count']} done, "
            f"{hours(m['burned_minutes'])} of {hours(m['estimated_minutes'])}"
            + (f", {m['attention_count']} need attention" if m["attention_count"] else "")
            for m in block["members"]
        )
    attention = block["attention"]
    lines.append("")
    lines.append(f"Needs attention: {len(attention)}")
    lines.extend(
        f"- {v['title']}"
        + (f" (#{v['github_issue_number']})" if v.get("github_issue_number") else "")
        + f": {', '.join(FLAG_LABELS[f] for f in v['flags'])}"
        + (f" – {', '.join(v['owners'])}" if v["owners"] else "")
        for v in attention[:limit]
    )
    if len(attention) > limit:
        lines.append(f"…and {len(attention) - limit} more.")
    return "\n".join(lines)


def _mentions(text, name):
    name = name.casefold().strip()
    if not name:
        return False
    first = name.split()[0]
    return bool(
        re.search(rf"\b{re.escape(name)}\b", text) or re.search(rf"\b{re.escape(first)}\b", text)
    )


def answer_question(blocks, question, actor_name=""):
    """Rule-based answers over scoped data. An LLM can later replace this routing."""
    text = question.casefold()
    named = [
        b for b in blocks if _mentions(text, b["project_name"]) or _mentions(text, b["sprint_name"])
    ]
    blocks = named or blocks
    tickets = [v | {"project": b["project_name"]} for b in blocks for v in b["tickets"]]
    members = [m | {"project": b["project_name"]} for b in blocks for m in b["members"]]
    if not blocks:
        return {"answer": "No active sprints are visible to you."}

    if re.search(r"\b(my|me|mine|i)\b", text) and actor_name:
        person = [m for m in members if m["name"].casefold() == actor_name.casefold()]
        if person:
            text += " " + actor_name.casefold()
    person = [m for m in members if _mentions(text, m["name"])]
    if person:
        chosen = {m["name"] for m in person}
        theirs = [v for v in tickets if chosen & set(v["owners"])]
        return {
            "answer": "; ".join(
                f"{m['name']} ({m['project']}): {m['completed_count']} of {m['ticket_count']} tickets "
                f"done, {hours(m['burned_minutes'])} burned of {hours(m['estimated_minutes'])} "
                f"estimated, {m['attention_count']} needing attention"
                for m in person
            ),
            "members": person,
            "tickets": theirs,
        }

    checks = [
        ("blocked", r"block|stuck|impediment"),
        ("stale", r"stale|no update|not updated|without update|inactive|recent update"),
        ("over_estimate", r"over ?estimate|overrun|exceed|more than estimate|over budget"),
        ("delayed", r"delay|late|overdue|behind|slip"),
    ]
    wanted = [flag for flag, pattern in checks if re.search(pattern, text)]
    if wanted or re.search(r"attention|risk|problem|issue", text):
        wanted = wanted or list(FLAG_LABELS)
        relevant = [v for v in tickets if set(v["flags"]) & set(wanted)]
        label = " or ".join(FLAG_LABELS[f].lower() for f in wanted)
        return {"answer": f"{len(relevant)} visible tickets are {label}.", "tickets": relevant}

    if re.search(r"burn|hour|capacity|remaining|on track|ideal|progress", text):
        parts = []
        for b in blocks:
            burn = b["burndown"]
            parts.append(
                f"{b['project_name']} {b['sprint_name']}: {hours(burn['burned_minutes'])} burned, "
                f"{hours(burn['actual_remaining_minutes'])} left of {hours(burn['available_minutes'])} "
                f"available (ideal remaining today {hours(burn['ideal_remaining_minutes'])})"
            )
        return {"answer": ". ".join(parts) + "."}

    if re.search(r"summary|report|standup|digest", text):
        return {"answer": "\n\n".join(render_summary(b) for b in blocks)}

    if re.search(r"member|owner|assignee|team|who|people", text):
        return {"answer": "Ticket summaries by team member.", "members": members}

    completed = sum(v["status"] == "done" for v in tickets)
    return {
        "answer": f"{completed} of {len(tickets)} visible tickets are complete across "
        f"{len(blocks)} active sprints. Ask about blockers, stale tickets, overruns, "
        "burndown, a team member, or the daily summary.",
        "tickets": tickets,
    }


@router.get("/sprint-progress")
def active_progress(request: Request, project_id: UUID | None = None):
    return secured(request, "report.read", lambda conn, actor: progress(conn, actor, project_id))


@router.get("/sprint-progress/summary")
def daily_summary(request: Request, project_id: UUID | None = None):
    def load(conn, actor):
        return [
            {
                "project_id": b["project_id"],
                "sprint_id": b["sprint_id"],
                "scope": b["scope"],
                "text": render_summary(b),
            }
            for b in progress(conn, actor, project_id)
        ]

    return secured(request, "report.read", load)


@router.post("/sprint-progress/query")
def query_progress(payload: Question, request: Request):
    def answer(conn, actor):
        name = rows(conn, "SELECT display_name FROM people.users WHERE id=%s", (actor.user_id,))
        return answer_question(
            progress(conn, actor, payload.project_id),
            payload.question,
            name[0]["display_name"] if name else "",
        )

    return secured(request, "report.read", answer)
