"""Google Chat interaction endpoint and scheduled private notifications."""

import json
import logging
import re
from uuid import NAMESPACE_URL, uuid5

import httpx
import urllib3
from fastapi import APIRouter, HTTPException, Request
from google.auth import exceptions
from google.auth.transport.urllib3 import Request as GoogleRequest
from google.oauth2 import id_token, service_account
from pydantic import ValidationError

from .chat_bedrock import ChatLookup, answer_chat_question, interpret_chat_question
from .chat_clarification import AmbiguousEmployee, resolve_choice, save_choice
from .chat_work_data import project_issues, pull_requests, review_status
from .config import Settings
from .mail import mail_enabled
from .relational_mail import enqueue_email

logger = logging.getLogger(__name__)
CHAT_API = "https://chat.googleapis.com/v1"
CHAT_SCOPE = "https://www.googleapis.com/auth/chat.bot"
GOOGLE_REQUEST = GoogleRequest(urllib3.PoolManager(timeout=urllib3.Timeout(total=8), retries=False))
CURRENT_TICKETS = re.compile(
    r"(?:(?:what are|show(?: me)?|list(?: me)?) )?"
    r"(?:my (?:(?P<status>current|open|closed|completed|assigned) )?tickets"
    r"|tickets assigned to me)(?: please)?[?.!]*",
    re.IGNORECASE,
)
MY_TICKET_COUNT = re.compile(
    r"how many (?:(?:open|closed|current|assigned) )?tickets do i have[?.!]*", re.IGNORECASE
)
TEAM_TICKETS = re.compile(
    r"(?:(?:what are|(?:show|list)(?: me)?(?: only)?) )?"
    r"(?:(?:my team|the team)(?:['’]s)?|(?P<employee>.+?)['’]s) "
    r"(?:(?P<status>current|open|closed|completed|assigned) )?(?:tickets|tasks)"
    r"(?: in (?P<project>.+?))?(?: please)?[?.!]*",
    re.IGNORECASE,
)
PENDING_REVIEWS = re.compile(
    r"(?:whose reviews(?: in my team)? are pending(?: in my team)?|who is pending (?:a )?review"
    r"|(?:(?:show(?: me)?|list(?: me)?) )?(?:(?:my team(?:['’]s)?|my) )?pending reviews)"
    r"(?: in (?P<project>.+?))?(?: please)?[?.!]*",
    re.IGNORECASE,
)
WORKED_TICKETS = re.compile(
    r"(?:what|which) (?:tickets|tasks) did (?P<employee>.+?) work on"
    r"(?: in (?P<project>.+?))?[?.!]*",
    re.IGNORECASE,
)
PROJECT_MANAGER = re.compile(
    r"(?:(?:who is|who['’]s) (?:the )?manager of (?P<employee>.+?)"
    r"|who manages (?P<managed>.+?)|(?:who is|who['’]s) my manager)"
    r"(?: in (?P<project>.+?))?[?.!]*",
    re.IGNORECASE,
)
TICKET_LIMIT = 10
TEAM_MEMBER_LIMIT = 20
TEAM_TICKET_PREVIEW = 3


def _workspace_url(origin: str, path: str) -> str:
    return f"{origin.rstrip('/')}/#/{path.lstrip('/')}"


PERSONAL_TICKETS = """
    WITH assigned AS (
            SELECT i.id, i.title, i.status, i.due_date, i.created_at, p.name,
                   i.status IN ('done', 'cancelled') AS is_closed
            FROM people.users u
            JOIN work.work_assignments a ON a.user_id = u.id
            JOIN work.work_items i ON i.id = a.item_id
            JOIN people.projects p ON p.id = i.project_id AND p.status = 'active'
            WHERE lower(u.email) = %s AND u.status = 'active'
              AND people.has_permission(u.id, 'work.read')
              AND tstzrange(a.valid_from, a.valid_to, '[)') @> transaction_timestamp()
              AND i.kind = 'ticket'
              AND (
                  people.has_role(u.id, 'ADMIN', transaction_timestamp())
                  OR EXISTS (
                      SELECT FROM people.memberships m
                      WHERE m.project_id = p.id AND m.user_id = u.id
                        AND tstzrange(m.valid_from, m.valid_to, '[)') @> transaction_timestamp()
                  )
              )
    )
"""


def _current_tickets(request: Request, config: Settings, email: str, *, closed: bool) -> str:
    from .relational_identity_routes import native_pool

    with native_pool(request).connection() as conn:
        tickets = conn.execute(
            PERSONAL_TICKETS
            + """
            SELECT id, title, status, due_date, name FROM assigned
            WHERE is_closed = %s
            ORDER BY due_date NULLS LAST, created_at DESC, id
            LIMIT %s
            """,
            (email, closed, TICKET_LIMIT + 1),
        ).fetchall()
    state = "closed" if closed else "open"
    if not tickets:
        return f"You have no {state} tickets available to view."
    lines = [f"Your {state} tickets, ordered by due date:"]
    for item_id, title, status, due_date, project in tickets[:TICKET_LIMIT]:
        due = f", due {due_date.isoformat()}" if due_date else ""
        label = status.replace("_", " ").capitalize()
        lines.append(
            f"• {_chat_text(title[:160])} — {_chat_text(project[:80])} ({label}{due})\n"
            f"{_workspace_url(config.frontend_origin, f'work-items/{item_id}')}"
        )
    if len(tickets) > TICKET_LIMIT:
        lines.append(f"Showing the first {TICKET_LIMIT}. See My Work in AcuityFlow for the rest.")
    return "\n".join(lines)


def _ticket_count(request: Request, email: str) -> str:
    from .relational_identity_routes import native_pool

    with native_pool(request).connection() as conn:
        opened, closed = conn.execute(
            PERSONAL_TICKETS
            + """
            SELECT count(*) FILTER (WHERE NOT is_closed), count(*) FILTER (WHERE is_closed)
            FROM assigned
            """,
            (email,),
        ).fetchone()
    return f"You have {opened + closed} assigned tickets: {opened} open and {closed} closed."


def _team_tickets(request: Request, config: Settings, email: str, lookup: ChatLookup) -> str:
    from .relational_identity_routes import native_pool

    employee = lookup.employee
    project = lookup.project
    completed = lookup.kind == "worked_tickets"
    closed = lookup.status == "closed"
    state = "closed" if closed else "open"
    preview = TICKET_LIMIT if employee else TEAM_TICKET_PREVIEW
    with native_pool(request).connection() as conn:
        teams = conn.execute(
            """
            WITH team AS (
                SELECT p.id AS project_id, p.name AS project_name, u.id AS employee_id,
                       u.display_name, u.email
                FROM people.users manager
                JOIN people.memberships lead ON lead.user_id = manager.id
                    AND lead.role = 'manager'
                    AND tstzrange(lead.valid_from, lead.valid_to, '[)') @> transaction_timestamp()
                JOIN people.projects p ON p.id = lead.project_id AND p.status = 'active'
                JOIN people.memberships member ON member.project_id = p.id
                    AND member.role = 'member'
                    AND tstzrange(member.valid_from, member.valid_to, '[)') @> transaction_timestamp()
                JOIN people.users u ON u.id = member.user_id
                    AND u.status = 'active' AND u.id <> manager.id
                WHERE lower(manager.email) = %(email)s AND manager.status = 'active'
                  AND people.has_role(manager.id, 'MANAGER', transaction_timestamp())
                  AND people.has_permission(manager.id, 'work.read')
                  AND (%(project)s::text IS NULL OR lower(p.name) = %(project)s
                       OR lower(p.code) = %(project)s)
                  AND (%(employee)s::text IS NULL OR %(employee)s IN (
                       lower(u.display_name), lower(u.email),
                       split_part(lower(trim(u.display_name)), ' ', 1)))
                ORDER BY p.name, u.display_name, p.id, u.id
                LIMIT %(member_limit)s
            )
            SELECT team.project_name, team.employee_id, team.display_name, team.email,
                   coalesce(max(t.total), 0), coalesce(
                       jsonb_agg(jsonb_build_array(t.id, t.title, t.status, t.due_date)
                           ORDER BY t.completion DESC NULLS LAST, t.due_date NULLS LAST,
                                    t.created_at DESC, t.id)
                           FILTER (WHERE t.id IS NOT NULL), '[]'::jsonb)
            FROM team
            LEFT JOIN LATERAL (
                SELECT i.id, i.title, i.status, i.due_date, i.created_at,
                       CASE WHEN %(completed)s THEN i.closed_at END AS completion,
                       count(*) OVER () AS total
                FROM work.work_assignments a
                JOIN work.work_items i ON i.id = a.item_id AND i.project_id = team.project_id
                WHERE a.user_id = team.employee_id
                  AND tstzrange(a.valid_from, a.valid_to, '[)') @> transaction_timestamp()
                  AND i.kind = 'ticket'
                  AND CASE WHEN %(completed)s THEN i.status = 'done'
                           ELSE (i.status IN ('done', 'cancelled')) = %(closed)s END
                ORDER BY completion DESC NULLS LAST, i.due_date NULLS LAST,
                         i.created_at DESC, i.id
                LIMIT %(preview)s
            ) t ON true
            GROUP BY team.project_id, team.project_name, team.employee_id, team.display_name,
                     team.email
            ORDER BY team.project_name, team.display_name, team.project_id, team.employee_id
            """,
            {
                "email": email,
                "project": project.lower() if project else None,
                "employee": employee.lower() if employee else None,
                "closed": closed,
                "completed": completed,
                "member_limit": TEAM_MEMBER_LIMIT + 1,
                "preview": preview,
            },
        ).fetchall()
    if not teams:
        return (
            "I couldn’t find a matching team member in a project you manage. "
            "Try the employee’s full AcuityFlow name or email and the project name or code."
        )
    if employee and len({employee_id for _, employee_id, *_ in teams}) > 1:
        raise AmbiguousEmployee([(name, address) for _, _, name, address, *_ in teams if address])

    lines = ["Completed tickets" if completed else f"Team {state} tickets"]
    for project_name, _, name, _, total, tickets in teams[:TEAM_MEMBER_LIMIT]:
        lines.append(
            f"\n{_chat_text(name[:80])} · {_chat_text(project_name[:80])} · "
            f"{total} {'completed' if completed else state}"
        )
        for item_id, title, status, due_date in tickets:
            when = f", due {due_date}" if due_date and not completed else ""
            label = status.replace("_", " ").capitalize()
            lines.append(
                f"• {_chat_text(title[:120])} ({label}{when})\n"
                f"{_workspace_url(config.frontend_origin, f'work-items/{item_id}')}"
            )
        if total > len(tickets):
            lines.append(f"Showing {len(tickets)} of {total}.")
    if len(teams) > TEAM_MEMBER_LIMIT:
        lines.append("Specify a project or employee to narrow the results.")
    return "\n".join(lines)


def _pending_reviews(request: Request, email: str, project: str | None) -> str:
    from .relational_identity_routes import native_pool

    with native_pool(request).connection() as conn:
        pending = conn.execute(
            """
            SELECT employee.display_name, p.name, c.name,
                   to_char(coalesce(f.deadline, c.deadline) AT TIME ZONE p.timezone,
                           'YYYY-MM-DD HH24:MI'),
                   p.timezone, coalesce(f.deadline, c.deadline) < transaction_timestamp() AS overdue
            FROM people.users manager
            JOIN review.review_submissions f ON f.assignee_id = manager.id
                AND f.kind = 'feedback' AND f.state = 'draft'
            JOIN review.reviews r ON r.id = f.review_id AND r.state = 'draft'
            JOIN review.review_cycles c ON c.id = r.cycle_id AND c.state = 'active'
            JOIN people.users employee ON employee.id = r.employee_id AND employee.status = 'active'
            JOIN people.projects p ON p.id = f.project_id AND p.status = 'active'
            WHERE lower(manager.email) = %(email)s AND manager.status = 'active'
              AND people.has_role(manager.id, 'MANAGER', transaction_timestamp())
              AND people.has_permission(manager.id, 'review.feedback')
              AND (%(project)s::text IS NULL OR lower(p.name) = %(project)s
                   OR lower(p.code) = %(project)s)
              AND EXISTS (
                  SELECT FROM people.memberships m
                  WHERE m.project_id = p.id AND m.user_id = manager.id AND m.role = 'manager'
                    AND tstzrange(m.valid_from, m.valid_to, '[)') @> transaction_timestamp()
              )
              AND EXISTS (
                  SELECT FROM people.memberships m
                  WHERE m.project_id = p.id AND m.user_id = employee.id AND m.role = 'member'
                    AND tstzrange(m.valid_from, m.valid_to, '[)') @> transaction_timestamp()
              )
            ORDER BY coalesce(f.deadline, c.deadline), employee.display_name, p.name, f.id
            LIMIT %(limit)s
            """,
            {
                "email": email,
                "project": project.lower() if project else None,
                "limit": TICKET_LIMIT + 1,
            },
        ).fetchall()
    if not pending:
        return "I found no pending feedback assignments for you in the matching projects you lead."
    lines = ["Your pending manager feedback"]
    for employee, project_name, cycle, deadline, timezone, overdue in pending[:TICKET_LIMIT]:
        due = "Overdue since" if overdue else "Due"
        lines.append(
            f"• {_chat_text(employee[:80])} · {_chat_text(project_name[:80])} · "
            f"{_chat_text(cycle[:80])}\n{due} {deadline} ({timezone})"
        )
    if len(pending) > TICKET_LIMIT:
        lines.append(f"Showing the first {TICKET_LIMIT}. Specify a project to narrow the results.")
    return "\n".join(lines)


def _project_managers(request: Request, email: str, lookup: ChatLookup) -> str:
    from .relational_identity_routes import native_pool

    with native_pool(request).connection() as conn:
        managers = conn.execute(
            """
            SELECT employee.id, employee.display_name, employee.email, p.name, manager.display_name
            FROM people.users viewer
            JOIN people.memberships member
              ON tstzrange(member.valid_from, member.valid_to, '[)') @> transaction_timestamp()
            JOIN people.users employee ON employee.id = member.user_id AND employee.status = 'active'
            JOIN people.projects p ON p.id = member.project_id AND p.status = 'active'
            JOIN people.memberships lead ON lead.project_id = p.id AND lead.role = 'manager'
              AND tstzrange(lead.valid_from, lead.valid_to, '[)') @> transaction_timestamp()
            JOIN people.users manager ON manager.id = lead.user_id AND manager.status = 'active'
            WHERE lower(viewer.email) = %(email)s AND viewer.status = 'active'
              AND people.has_permission(viewer.id, 'work.read')
              AND (%(project)s::text IS NULL OR lower(p.name) = %(project)s
                   OR lower(p.code) = %(project)s)
              AND (
                (%(employee)s::text IS NULL AND employee.id = viewer.id)
                OR (
                  %(employee)s IN (lower(employee.display_name), lower(employee.email),
                      split_part(lower(trim(employee.display_name)), ' ', 1))
                  AND (employee.id = viewer.id OR (
                    lead.user_id = viewer.id AND member.role = 'member'
                    AND people.has_role(viewer.id, 'MANAGER', transaction_timestamp())
                  ))
                )
              )
            ORDER BY p.name, employee.display_name, p.id, employee.id
            LIMIT %(limit)s
            """,
            {
                "email": email,
                "project": lookup.project.lower() if lookup.project else None,
                "employee": lookup.employee.lower() if lookup.employee else None,
                "limit": TICKET_LIMIT + 1,
            },
        ).fetchall()
    if not managers:
        return "I couldn’t find a current project manager for that person in your project scope."
    if len({employee_id for employee_id, *_ in managers}) > 1:
        raise AmbiguousEmployee([(name, address) for _, name, address, *_ in managers if address])
    lines = [
        f"{_chat_text(manager[:80])} manages {_chat_text(employee[:80])} "
        f"in {_chat_text(project[:80])}."
        for _, employee, _, project, manager in managers[:TICKET_LIMIT]
    ]
    if len(managers) > TICKET_LIMIT:
        lines.append("Include the project name or code to narrow the results.")
    return "\n".join(lines)


def _chat_lookup(question: str) -> ChatLookup | None:
    for pattern, kind in (
        (MY_TICKET_COUNT, "my_ticket_count"),
        (CURRENT_TICKETS, "my_tickets"),
        (WORKED_TICKETS, "worked_tickets"),
        (TEAM_TICKETS, "team_tickets"),
        (PENDING_REVIEWS, "pending_reviews"),
        (PROJECT_MANAGER, "project_manager"),
    ):
        if match := pattern.fullmatch(question):
            fields = match.groupdict()
            status = (fields.get("status") or "").lower()
            try:
                return ChatLookup(
                    kind=kind,
                    status="closed" if status in {"closed", "completed"} else "open",
                    employee=fields.get("employee") or fields.get("managed"),
                    project=fields.get("project"),
                )
            except ValidationError:
                return None
    return None


def _lookup_reply(request: Request, config: Settings, email: str, lookup: ChatLookup) -> str:
    if lookup.kind == "my_tickets":
        return _current_tickets(request, config, email, closed=lookup.status == "closed")
    if lookup.kind == "my_ticket_count":
        return _ticket_count(request, email)
    if lookup.kind == "pending_reviews":
        return _pending_reviews(request, email, lookup.project)
    if lookup.kind == "project_manager":
        return _project_managers(request, email, lookup)
    if lookup.kind == "project_issues":
        return project_issues(request, config, email, lookup)
    if lookup.kind in {"pull_requests", "pull_request_reviews"}:
        return pull_requests(request, config, email, lookup)
    if lookup.kind == "review_status":
        return review_status(request, email, lookup)
    return _team_tickets(request, config, email, lookup)


def chat_router(config: Settings) -> APIRouter:
    router = APIRouter()
    email_by_chat_id = {user_id: email for email, user_id in config.google_chat_users.items()}

    @router.post("/api/v2/integrations/google-chat/events", include_in_schema=False)
    def interact(event: dict, request: Request):
        if not config.google_chat_endpoint_url or not config.google_chat_invoker_email:
            raise HTTPException(404, "Google Chat interactions are disabled")
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "Google Chat bearer token required")
        try:
            claims = id_token.verify_oauth2_token(
                token, GOOGLE_REQUEST, audience=config.google_chat_endpoint_url
            )
        except (exceptions.TransportError, urllib3.exceptions.HTTPError) as exc:
            raise HTTPException(503, "Google token verification unavailable") from exc
        except (ValueError, exceptions.GoogleAuthError) as exc:
            raise HTTPException(401, "Invalid Google Chat bearer token") from exc
        if (
            claims.get("email_verified") is not True
            or claims.get("email") != config.google_chat_invoker_email
        ):
            raise HTTPException(401, "Unexpected Google Chat caller")

        chat = event.get("chat") or {}
        payload = chat.get("messagePayload")
        if payload is None:
            return {}
        space = payload.get("space") or chat.get("space") or {}
        incoming = payload.get("message") or {}
        user = chat.get("user") or incoming.get("sender") or {}
        user_name = user.get("name", "")
        message = "Open a direct message with AcuityFlow and ask “What are my current tickets?”"
        direct = space.get("type") == "DM" or space.get("spaceType") == "DIRECT_MESSAGE"
        if direct and re.fullmatch(r"users/[0-9]+", user_name):
            chat_id = user_name.removeprefix("users/")
            email = email_by_chat_id.get(chat_id)
            query = " ".join((incoming.get("text") or "").split())
            message = (
                "Ask “What are my open tickets?” or “What are my closed tickets?” "
                "Managers can ask “Show my team’s open tickets in [project].” "
                "Or ask “Whose reviews in my team are pending?” "
                "You can also ask “Who is my manager?” "
                f"Your Google Chat user ID is {chat_id}."
            )
            lookup = _chat_lookup(query) if len(query) <= 1500 else None
            salutation = query.lower().strip("!?.") in {"hello", "hi", "hey"}
            if salutation:
                message = (
                    "Hi! I can help with AcuityFlow tickets and reviews. "
                    f"Your Google Chat user ID is {chat_id}."
                )
            elif not email and lookup:
                message = (
                    "Ask your AcuityFlow administrator to link your account. "
                    f"Your Google Chat user ID is {chat_id}."
                )
            elif email:
                lookups = [lookup] if lookup else []
                interpreted = []
                chosen, clarification = resolve_choice(request, chat_id, email, query)
                if clarification:
                    message = clarification
                elif chosen:
                    lookups = [chosen]
                elif query.lower().strip("!?.") not in {"help", "my id"} and (
                    not lookups or re.search(r"\b(?:and|also)\b", query, flags=re.IGNORECASE)
                ):
                    interpreted = interpret_chat_question(config, query)
                    lookups = interpreted or lookups
                if lookups:
                    facts = []
                    answer = ""
                    for lookup in lookups:
                        try:
                            facts.append(_lookup_reply(request, config, email, lookup))
                        except AmbiguousEmployee as match:
                            if len(match.choices) < 2:
                                facts.append(
                                    "More than one person matches. Use their full name or work email."
                                )
                            else:
                                facts.append(save_choice(request, chat_id, email, lookup, match))
                            break
                    else:
                        if interpreted:
                            answer = answer_chat_question(config, query, facts)
                    message = answer or "\n\n".join(facts)
        return {
            "hostAppDataAction": {
                "chatDataAction": {"createMessageAction": {"message": {"text": message}}}
            }
        }

    return router


DUE_NOTIFICATIONS = """
    WITH active_assignments AS (
        SELECT id, item_id, user_id FROM work.work_assignments
        WHERE tstzrange(valid_from, valid_to, '[)') @> transaction_timestamp()
    ), candidates AS (
        SELECT d.event_key, a.user_id, i.title, i.id AS item_id, 'assignment' AS kind,
            NULL::text AS context, NULL::text AS deadline
        FROM ops.google_chat_deliveries d
        JOIN active_assignments a ON a.id = d.assignment_id
        JOIN work.work_items i ON i.id = a.item_id
        JOIN people.projects p ON p.id = i.project_id AND p.status = 'active'
        WHERE d.sent_at IS NULL AND d.retry_at <= transaction_timestamp()
            AND i.kind = 'ticket' AND i.status NOT IN ('done', 'cancelled')
            AND EXISTS (
                SELECT FROM people.memberships m
                WHERE m.user_id = a.user_id AND m.project_id = i.project_id
                    AND tstzrange(m.valid_from, m.valid_to, '[)') @> transaction_timestamp()
            )
        UNION
        SELECT concat('sprint:', s.id, ':', i.id, ':', a.user_id, ':', s.end_date),
            a.user_id, i.title, i.id, 'sprint', s.name, s.end_date::text
        FROM work.sprints s
        JOIN people.projects p ON p.id = s.project_id AND p.status = 'active'
        JOIN work.sprint_items si ON si.sprint_id = s.id AND si.project_id = p.id
        JOIN work.work_items i ON i.id = si.item_id AND i.project_id = p.id
        JOIN active_assignments a ON a.item_id = i.id
        WHERE s.state = 'active' AND si.added_at <= transaction_timestamp()
            AND (si.removed_at IS NULL OR si.removed_at > transaction_timestamp())
            AND i.kind = 'ticket' AND i.status NOT IN ('done', 'cancelled')
            AND EXISTS (
                SELECT FROM people.memberships m
                WHERE m.user_id = a.user_id AND m.project_id = i.project_id
                    AND tstzrange(m.valid_from, m.valid_to, '[)') @> transaction_timestamp()
            )
            AND (
                i.due_date > s.end_date
                OR (transaction_timestamp() AT TIME ZONE p.timezone)::date
                    + %(sprint_days)s >= s.end_date
            )
        UNION ALL
        SELECT concat('review:', f.id, ':', f.assignee_id, ':',
                      extract(epoch FROM coalesce(f.deadline, c.deadline))),
            f.assignee_id, employee.display_name, r.id, 'review', p.name,
            to_char(coalesce(f.deadline, c.deadline) AT TIME ZONE p.timezone,
                    'YYYY-MM-DD HH24:MI') || ' (' || p.timezone || ')'
        FROM review.review_submissions f
        JOIN review.reviews r ON r.id = f.review_id AND r.state = 'draft'
        JOIN review.review_cycles c ON c.id = r.cycle_id AND c.state = 'active'
        JOIN people.users employee ON employee.id = r.employee_id
        JOIN people.projects p ON p.id = f.project_id
        WHERE f.kind = 'feedback' AND f.state = 'draft'
            AND coalesce(f.deadline, c.deadline) > transaction_timestamp()
            AND coalesce(f.deadline, c.deadline) <=
                transaction_timestamp() + make_interval(hours => %(review_hours)s)
    )
    SELECT c.*, lower(u.email) AS email
    FROM candidates c
    JOIN people.users u ON u.id = c.user_id AND u.status = 'active'
    LEFT JOIN ops.google_chat_deliveries d ON d.event_key = c.event_key
    WHERE (%(email_enabled)s OR lower(u.email) = ANY(%(emails)s))
        AND NOT EXISTS (
            SELECT FROM ops.jobs j WHERE j.dedupe_key = 'email:chat-fallback:' || c.event_key
        )
        AND d.sent_at IS NULL
        AND (d.retry_at IS NULL OR d.retry_at <= transaction_timestamp())
    ORDER BY CASE c.kind WHEN 'review' THEN 0 WHEN 'assignment' THEN 1 ELSE 2 END,
        c.event_key
    LIMIT 25
"""

CLAIM_DELIVERY = """
    INSERT INTO ops.google_chat_deliveries (event_key, retry_at)
    VALUES (%s, now() + interval '10 minutes')
    ON CONFLICT (event_key) DO UPDATE SET retry_at = excluded.retry_at
    WHERE google_chat_deliveries.sent_at IS NULL AND google_chat_deliveries.retry_at <= now()
    RETURNING event_key
"""


def _chat_text(value: str) -> str:
    # Keep application data from being interpreted as a Chat mention or formatted link.
    return value.replace("<", "‹").replace(">", "›")


def _message(event: dict, origin: str) -> str:
    title = _chat_text(event["title"])
    if event["kind"] == "review":
        project = _chat_text(event["context"])
        route = f"reviews?review={event['item_id']}" if event.get("item_id") else "reviews"
        return (
            f"Your feedback for {title} in {project} is still pending. "
            f"Deadline: {event['deadline']}.\n{_workspace_url(origin, route)}"
        )
    link = _workspace_url(origin, f"work-items/{event['item_id']}")
    if event["kind"] == "assignment":
        return f"You were assigned an issue: {title}.\n{link}"
    sprint = _chat_text(event["context"])
    return (
        f"Your issue is still open: {title}. "
        f"Check whether it can be completed by the end of {sprint} ({event['deadline']}).\n{link}"
    )


def _send_message(client: httpx.Client, chat_id: str, event_key: str, message: str) -> None:
    response = client.get(
        f"{CHAT_API}/spaces:findDirectMessage", params={"name": f"users/{chat_id}"}
    )
    response.raise_for_status()
    space = response.json()["name"]
    if not re.fullmatch(r"spaces/[A-Za-z0-9_-]+", space):
        raise ValueError("Google Chat returned an invalid space name")
    delivery_id = uuid5(NAMESPACE_URL, f"acuityflow:google-chat:{event_key}")
    # A stable message ID prevents duplicate messages after an ambiguous timeout.
    response = client.post(
        f"{space}/messages",
        params={"requestId": str(delivery_id), "messageId": f"client-{delivery_id}"},
        json={"text": message},
    )
    if (
        response.status_code == 409
        and response.json().get("error", {}).get("status") == "ALREADY_EXISTS"
    ):
        return
    response.raise_for_status()


def _queue_event_email(conn, config: Settings, event: dict) -> None:
    subjects = {
        "assignment": "New AcuityFlow ticket assignment",
        "sprint": "AcuityFlow sprint deadline reminder",
        "review": "AcuityFlow review feedback reminder",
    }
    enqueue_email(
        conn,
        recipient=event["email"],
        subject=subjects[event["kind"]],
        text_body=_message(event, config.frontend_origin),
        dedup_key=f"chat-fallback:{event['event_key']}",
    )


def send_google_chat_notifications(pool, config: Settings) -> None:
    from psycopg.rows import dict_row

    email_enabled = mail_enabled(config)
    chat_users = config.google_chat_users if config.google_chat_enabled else {}
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cursor:
        events = cursor.execute(
            DUE_NOTIFICATIONS,
            {
                "sprint_days": config.google_chat_sprint_days,
                "review_hours": config.google_chat_review_hours,
                "emails": list(chat_users),
                "email_enabled": email_enabled,
            },
        ).fetchall()
    chat_events = []
    for event in events:
        if event["email"] in chat_users:
            chat_events.append(event)
        elif email_enabled:
            with pool.connection() as conn:
                _queue_event_email(conn, config, event)
    if not chat_events:
        return
    try:
        account = json.loads(config.google_chat_service_account_json.get_secret_value())
        credentials = service_account.Credentials.from_service_account_info(
            account, scopes=[CHAT_SCOPE]
        )
        credentials.refresh(GOOGLE_REQUEST)
    except (exceptions.GoogleAuthError, urllib3.exceptions.HTTPError, ValueError, TypeError):
        if not email_enabled:
            raise
        logger.warning("Google Chat authentication failed, queuing email fallback")
        with pool.connection() as conn:
            for event in chat_events:
                _queue_event_email(conn, config, event)
        return
    with httpx.Client(
        base_url=CHAT_API,
        headers={"Authorization": f"Bearer {credentials.token}"},
        timeout=8,
    ) as client:
        for event in chat_events:
            key = event["event_key"]
            with pool.connection() as conn:
                claimed = conn.execute(CLAIM_DELIVERY, (key,)).fetchone()
            if not claimed:
                continue
            try:
                _send_message(
                    client,
                    chat_users[event["email"]],
                    key,
                    _message(event, config.frontend_origin),
                )
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                logger.warning("Google Chat delivery %s failed (%s)", key, type(exc).__name__)
                if email_enabled:
                    with pool.connection() as conn:
                        _queue_event_email(conn, config, event)
            else:
                with pool.connection() as conn:
                    conn.execute(
                        "UPDATE ops.google_chat_deliveries SET sent_at = now() WHERE event_key = %s",
                        (key,),
                    )
