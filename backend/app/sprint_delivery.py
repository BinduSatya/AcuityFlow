"""Send one consolidated sprint report per working day through Teams, with email fallback.

``SPRINT_TEAMS_WEBHOOKS`` is a JSON object whose keys are a project UUID (the team chat)
or a recipient's email address (a lead's own chat) and whose values are Teams Workflows
webhook URLs. Recipients that no webhook reaches, or whose webhook fails, receive email.
"""

import json
from types import SimpleNamespace
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

from .job_queue import RetryableJobError, enqueue_job
from .mail import mail_enabled
from .relational_mail import deliver_email
from .relational_work import rows

ALLOWED_HOSTS = ("logic.azure.com", "environment.api.powerplatform.com")


def _safe(url):
    try:
        parsed = urlsplit(url or "")
    except ValueError:
        return None
    if (
        parsed.scheme == "https"
        and parsed.hostname
        and not parsed.username
        and not parsed.password
        and any(parsed.hostname.endswith("." + domain) for domain in ALLOWED_HOSTS)
    ):
        return url
    return None


def webhook_map(settings):
    raw = settings.sprint_teams_webhooks
    try:
        values = json.loads(raw.get_secret_value()) if raw else {}
    except (AttributeError, TypeError, ValueError):
        return {}
    if not isinstance(values, dict):
        return {}
    return {str(k).casefold(): v for k, v in values.items() if isinstance(v, str) and _safe(v)}


def routes(settings, project_id, recipients):
    """Teams routes as (url, recipients it reaches); a project chat reaches every recipient."""
    hooks = webhook_map(settings)
    result = []
    if str(project_id).casefold() in hooks:
        result.append((hooks[str(project_id).casefold()], set(recipients)))
    for recipient in recipients:
        url = hooks.get(recipient.casefold())
        if url and all(url != existing for existing, _ in result):
            result.append((url, {recipient}))
    return result


def working_day(conn, sprint, day):
    from .relational_capacity import calendar_data, rules_for

    rules = rules_for(
        calendar_data(conn, {"id": sprint["project_id"], "calendar_id": sprint["calendar_id"]}),
        day,
    )
    override = rules["overrides"].get(day.isoformat())
    if override is not None:
        return override > 0
    return (
        day.isoweekday() in rules["weekdays"]
        and day.isoformat() not in rules["holidays"]
        and bool(rules["daily_minutes"])
    )


def enqueue_sprint_summaries(conn, now, settings):
    if not settings.sprint_teams_webhooks and not mail_enabled(settings):
        return 0
    active = rows(
        conn,
        """
        SELECT s.id,s.project_id,s.name,s.state,s.start_date,s.end_date,s.started_at,
            s.capacity_rules,s.planning_baseline,p.name AS project_name,p.timezone,p.calendar_id,
            p.organisation_id,
            ARRAY(SELECT DISTINCT u.email FROM people.memberships m
                JOIN people.users u ON u.id=m.user_id AND u.organisation_id=p.organisation_id
                WHERE m.project_id=p.id AND m.role='manager' AND u.status='active'
                  AND u.email IS NOT NULL AND tstzrange(m.valid_from,m.valid_to,'[)') @> %s
                  AND people.has_role(u.id,'MANAGER',%s) AND people.has_permission(u.id,'report.read')
            ) AS recipients
        FROM work.sprints s JOIN people.projects p ON p.id=s.project_id
        WHERE s.state='active' AND p.status='active'
        ORDER BY s.id
    """,
        (now, now),
    )
    from .sprint_progress import render_summary, sprint_block

    queued = 0
    for sprint in active:
        local = now.astimezone(ZoneInfo(sprint["timezone"]))
        day = local.date()
        recipients = [v for v in sprint["recipients"] if v]
        if (
            local.hour < settings.sprint_summary_hour
            or not recipients
            or not sprint["start_date"] <= day <= sprint["end_date"]
            or not working_day(conn, sprint, day)
        ):
            continue
        if not routes(settings, sprint["project_id"], recipients) and not mail_enabled(settings):
            continue
        project = {
            "id": sprint["project_id"],
            "name": sprint["project_name"],
            "timezone": sprint["timezone"],
            "calendar_id": sprint["calendar_id"],
            "organisation_id": sprint["organisation_id"],
        }
        # Managers receive the whole project, exactly as the dashboard shows it to them.
        reader = SimpleNamespace(
            roles={"ADMIN"}, user_id=None, organisation_id=sprint["organisation_id"]
        )
        block = sprint_block(conn, reader, project, sprint, now)
        enqueue_job(
            conn,
            kind="delivery",
            dedupe_key=f"sprint-summary:{sprint['id']}:{day}",
            payload={
                "kind": "sprint_summary",
                "project_id": str(sprint["project_id"]),
                "recipients": recipients,
                "subject": f"Daily sprint summary: {sprint['project_name']} {sprint['name']} – {day}",
                "text_body": render_summary(block, limit=25),
            },
        )
        queued += 1
    return queued


def teams_card(subject, body):
    return {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": {
                    "type": "AdaptiveCard",
                    "version": "1.2",
                    "body": [
                        {"type": "TextBlock", "text": subject, "weight": "Bolder", "wrap": True},
                        {"type": "TextBlock", "text": body, "wrap": True},
                    ],
                },
            }
        ],
    }


def deliver_notification(settings, job, post=httpx.post, send=None):
    if job.payload.get("kind") != "sprint_summary":
        return deliver_email(settings, job)
    payload = job.payload
    recipients = payload.get("recipients") or [payload["recipient"]]
    reached = set()
    for url, audience in routes(settings, payload["project_id"], recipients):
        try:
            response = post(
                url,
                timeout=8,
                follow_redirects=False,
                json=teams_card(payload["subject"], payload["text_body"]),
            )
            if response.is_success:
                reached |= audience
        except httpx.HTTPError:
            continue
    missing = [v for v in recipients if v not in reached]
    if not missing:
        return
    if not mail_enabled(settings):
        raise RetryableJobError()
    if send is None:
        from .mail import send_mail as send
    for index, recipient in enumerate(missing):
        send(
            settings,
            recipient=recipient,
            subject=payload["subject"],
            text_body=payload["text_body"],
            message_id=f"<{job.id}.{index}@acuityflow>",
        )
