"""Project-local check-in reminders and scoped in-app notifications."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .config import Settings
from .daily_mail import checkin_email, incomplete_email, report_email
from .mail import mail_enabled
from .relational_identity import require_actor
from .relational_identity_routes import SESSION_COOKIE, native_pool
from .relational_work import audit, project_scope, required, row, rows, secured

router = APIRouter(prefix="/api/v2", tags=["Relational notifications"])
POLICY_KIND = "notification_policy"
LOCAL_TIME = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"
NOTIFICATION_FIELDS = (
    "id, channel, state, subject, content, scheduled_at, sent_at, read_at, version"
)


class CheckinPolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=0)
    enabled: bool
    local_time: str = Field(pattern=LOCAL_TIME)


def policy_key(project_id: UUID) -> str:
    return f"project-checkin:{project_id}"


def latest_policy(conn: Connection, project_id: UUID) -> dict | None:
    return row(
        conn,
        """
        SELECT id, version, revision, state, config FROM ops.settings
        WHERE kind = %s AND setting_key = %s
        ORDER BY revision DESC LIMIT 1
        """,
        (POLICY_KIND, policy_key(project_id)),
    )


def expose_policy(policy: dict | None) -> dict:
    if policy is None:
        return {"revision": 0, "enabled": False, "local_time": None}
    return {
        "revision": policy["revision"],
        "enabled": policy["state"] == "active",
        "local_time": policy["config"]["local_time"],
    }


@router.get("/projects/{project_id}/checkin-policy")
def get_checkin_policy(project_id: UUID, request: Request):
    with native_pool(request).connection() as conn:
        actor = require_actor(conn, request.cookies.get(SESSION_COOKIE))
        actor.require("project.manage")
        project_scope(conn, actor, project_id, manage=True)
        return expose_policy(latest_policy(conn, project_id))


@router.put("/projects/{project_id}/checkin-policy")
def set_checkin_policy(project_id: UUID, payload: CheckinPolicyUpdate, request: Request):
    def update(conn, actor):
        project_scope(conn, actor, project_id, manage=True)
        current = latest_policy(conn, project_id)
        if expose_policy(current)["revision"] != payload.revision:
            raise HTTPException(409, "Check-in policy revision changed")
        policy = row(
            conn,
            """
            INSERT INTO ops.settings (kind, setting_key, revision, state, config, owner_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, version, revision, state, config
            """,
            (
                POLICY_KIND,
                policy_key(project_id),
                payload.revision + 1,
                "active" if payload.enabled else "disabled",
                Jsonb({"local_time": payload.local_time}),
                actor.user_id,
            ),
        )
        audit(conn, actor, "checkin_policy", "policy_configured", policy, current)
        return expose_policy(policy)

    return secured(request, "project.manage", update)


@router.get("/notifications")
def list_notifications(
    request: Request,
    unread_only: bool = False,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    with native_pool(request).connection() as conn:
        actor = require_actor(conn, request.cookies.get(SESSION_COOKIE))
        actor.require("work.read")
        return rows(
            conn,
            f"""
            SELECT {NOTIFICATION_FIELDS} FROM ops.notifications
            WHERE recipient_id = %s AND (NOT %s OR read_at IS NULL)
            ORDER BY scheduled_at DESC, id DESC LIMIT %s OFFSET %s
            """,
            (actor.user_id, unread_only, limit, offset),
        )


@router.patch("/notifications/{notification_id}/read")
def mark_notification_read(notification_id: UUID, request: Request):
    def mark(conn, actor):
        found = row(
            conn,
            f"""
            UPDATE ops.notifications
            SET read_at = now(), state = 'read', updated_at = now(), version = version + 1
            WHERE id = %s AND recipient_id = %s AND read_at IS NULL
            RETURNING {NOTIFICATION_FIELDS}
            """,
            (notification_id, actor.user_id),
        )
        if found:
            return found
        return required(
            row(
                conn,
                f"""
                SELECT {NOTIFICATION_FIELDS} FROM ops.notifications
                WHERE id = %s AND recipient_id = %s
                """,
                (notification_id, actor.user_id),
            ),
            "Notification",
        )

    return secured(request, "work.read", mark)


def send_due_checkin_reminders(
    conn: Connection, when: datetime, *, settings: Settings | None = None
) -> int:
    """Schedule one in-app reminder per project, recipient, and business date."""
    if when.tzinfo is None or when.utcoffset() is None:
        raise ValueError("Check-in reminder time must be timezone-aware")
    inserted = conn.execute(
        f"""
        WITH {DAILY_POLICY_CTE}, candidates AS (
            SELECT m.user_id, u.email, t.policy_id, t.name, t.business_date, t.checkin_at, t.at,
                   concat('checkin-reminder:', t.project_id, ':',
                          m.user_id, ':', t.business_date) AS key
            FROM business_days AS t
            JOIN people.memberships AS m
                ON m.project_id = t.project_id
                AND m.valid_from <= t.at AND (m.valid_to IS NULL OR m.valid_to > t.at)
            JOIN people.users AS u ON u.id = m.user_id AND u.status = 'active'
            WHERE t.at >= t.checkin_at AND NOT EXISTS (
                SELECT FROM work.work_entries AS entry
                WHERE entry.kind = 'checkin' AND entry.user_id = m.user_id
                  AND entry.project_id = t.project_id AND entry.business_date = t.business_date
            )
        ), new_notifications AS (
            INSERT INTO ops.notifications (
                recipient_id, policy_id, channel, state, subject, content,
                scheduled_at, sent_at, dedupe_key
            )
            SELECT user_id, policy_id, 'in_app', 'unread', 'Daily check-in',
                   'Submit today''s check-in for ' || name || '.', checkin_at, at, key
            FROM candidates
            ON CONFLICT (dedupe_key) DO NOTHING
            RETURNING id, version, recipient_id, dedupe_key
        ), audit AS (
            INSERT INTO ops.history (
                entity_kind, entity_id, entity_revision, event_type, occurred_at, after_data
            )
            SELECT 'notification', id, version, 'checkin_reminder_sent', %s,
                   jsonb_build_object('recipient_id', recipient_id)
            FROM new_notifications
        )
        SELECT c.email, n.dedupe_key, c.name, c.business_date
        FROM new_notifications AS n JOIN candidates AS c ON c.key = n.dedupe_key
        """,
        (when, LOCAL_TIME, when),
    ).fetchall()
    if settings is not None and mail_enabled(settings):
        from .relational_mail import enqueue_email

        origin = settings.frontend_origin.rstrip("/")
        for recipient, key, project, day in inserted:
            if recipient:
                message = checkin_email(project, day, f"{origin}/#/work-entries")
                enqueue_email(
                    conn,
                    recipient=recipient,
                    dedup_key=key,
                    subject=message.subject,
                    text_body=message.text_body,
                    html_body=message.html_body,
                )
    return len(inserted)


DAILY_POLICY_CTE = """
        settings_at_revision AS (
            SELECT DISTINCT ON (setting_key) id, setting_key, state, config
            FROM ops.settings
            WHERE kind = 'notification_policy' AND setting_key LIKE 'project-checkin:%%'
            ORDER BY setting_key, revision DESC
        ), local_times AS MATERIALIZED (
            SELECT p.id AS project_id, p.name, p.timezone, policy.id AS policy_id,
                   policy.config->>'local_time' AS local_time,
                   calendar.config AS calendar,
                   input.at, input.at AT TIME ZONE p.timezone AS local_at
            FROM settings_at_revision AS policy
            JOIN people.projects AS p ON policy.setting_key = 'project-checkin:' || p.id
            LEFT JOIN ops.settings AS calendar
                ON p.calendar_id = calendar.id AND calendar.kind = 'calendar'
            CROSS JOIN (SELECT %s::timestamptz AS at) AS input
            WHERE p.status = 'active' AND policy.state = 'active'
              AND policy.config->>'local_time' ~ %s
        ), business_days AS (
            SELECT *, local_at::date AS business_date,
                   (local_at::date + local_time::time) AT TIME ZONE timezone AS checkin_at,
                   (local_at::date + greatest('19:00'::time, local_time::time))
                       AT TIME ZONE timezone AS report_at
            FROM local_times
            WHERE CASE WHEN jsonb_typeof(calendar->'weekdays') = 'array'
                    THEN calendar->'weekdays' @> to_jsonb(extract(isodow FROM local_at)::int)
                    ELSE extract(isodow FROM local_at) <= 5 END
              AND NOT coalesce(calendar->'holidays' @> to_jsonb(local_at::date::text), false)
        )
"""


def send_due_daily_reports(conn: Connection, when: datetime, *, settings: Settings) -> int:
    """Create the project-local report and queue mail when delivery is configured."""
    if when.tzinfo is None or when.utcoffset() is None:
        raise ValueError("Daily report time must be timezone-aware")
    from .relational_mail import enqueue_email

    email_enabled = mail_enabled(settings)
    recipients = rows(
        conn,
        f"""
        WITH {DAILY_POLICY_CTE}, due_projects AS (
            SELECT *
            FROM business_days
            WHERE at >= report_at
        ), recipients AS (
            SELECT t.*, u.id AS user_id, u.email,
                   people.has_role(u.id, 'ADMIN', t.at)
                   OR (coalesce(m.role = 'manager', false)
                       AND people.has_role(u.id, 'MANAGER', t.at)) AS project_scope,
                   concat('daily-report:', t.project_id, ':', u.id, ':', t.business_date) AS key
            FROM due_projects AS t
            JOIN people.projects AS p ON p.id = t.project_id
            JOIN people.users AS u ON u.status = 'active' AND u.organisation_id=p.organisation_id
            LEFT JOIN people.memberships AS m
                ON m.project_id = t.project_id AND m.user_id = u.id
               AND m.valid_from <= t.at AND (m.valid_to IS NULL OR m.valid_to > t.at)
            WHERE (m.user_id IS NOT NULL OR people.has_role(u.id, 'ADMIN', t.at))
              AND people.has_permission(u.id, 'work.read')
        )
        SELECT r.project_id, r.name, r.policy_id, r.business_date, r.report_at, r.user_id,
               r.email, r.project_scope, r.key, coalesce(c.state, 'missing') AS checkin_state
        FROM recipients AS r
        LEFT JOIN work.work_entries AS c ON c.kind = 'checkin'
            AND c.user_id = r.user_id AND c.project_id = r.project_id
            AND c.business_date = r.business_date
        WHERE NOT EXISTS (SELECT FROM ops.notifications WHERE dedupe_key = r.key)
        ORDER BY r.project_id, r.user_id
        """,
        (when, LOCAL_TIME),
    )
    origin = settings.frontend_origin.rstrip("/")
    created = 0
    for recipient in recipients:
        tickets = rows(
            conn,
            """
            SELECT i.id, i.title, i.status,
                   i.status = 'done'
                   AND (i.closed_at AT TIME ZONE p.timezone)::date = %s AS completed_today,
                   EXISTS (
                       SELECT FROM work.work_assignments AS a
                       WHERE a.item_id = i.id AND a.user_id = %s
                         AND a.valid_from <= %s AND (a.valid_to IS NULL OR a.valid_to > %s)
                   ) AS assigned
            FROM work.work_items AS i
            JOIN people.projects AS p ON p.id = i.project_id
            WHERE i.project_id = %s AND i.kind = 'ticket'
            ORDER BY i.title, i.id
            """,
            (
                recipient["business_date"],
                recipient["user_id"],
                when,
                when,
                recipient["project_id"],
            ),
        )
        scoped = [item for item in tickets if recipient["project_scope"] or item["assigned"]]
        incomplete = [item for item in scoped if item["status"] not in {"done", "cancelled"}]
        message = report_email(
            recipient["name"],
            recipient["business_date"],
            f"{origin}/#/my-work",
            project_scope=recipient["project_scope"],
            completed=sum(bool(item["completed_today"]) for item in scoped),
            open_items=len(incomplete),
            blocked=sum(item["status"] == "blocked" for item in scoped),
            checkin_state=recipient["checkin_state"],
        )
        inserted = conn.execute(
            """
            INSERT INTO ops.notifications (
                recipient_id, policy_id, channel, state, subject, content,
                scheduled_at, sent_at, dedupe_key
            ) VALUES (%s, %s, 'in_app', 'unread', %s, %s, %s, %s, %s)
            ON CONFLICT (dedupe_key) DO NOTHING
            """,
            (
                recipient["user_id"],
                recipient["policy_id"],
                message.subject,
                message.text_body,
                recipient["report_at"],
                when,
                recipient["key"],
            ),
        )
        if not inserted.rowcount:
            continue
        created += 1
        if not email_enabled or not recipient["email"]:
            continue
        enqueue_email(
            conn,
            recipient=recipient["email"],
            dedup_key=recipient["key"],
            subject=message.subject,
            text_body=message.text_body,
            html_body=message.html_body,
        )
        own_incomplete = [
            (item["title"], item["status"].replace("_", " "), f"{origin}/#/work-items/{item['id']}")
            for item in incomplete
            if item["assigned"]
        ]
        if own_incomplete:
            personal = incomplete_email(
                recipient["name"],
                recipient["business_date"],
                f"{origin}/#/my-work",
                own_incomplete,
            )
            enqueue_email(
                conn,
                recipient=recipient["email"],
                dedup_key=f"{recipient['key']}:incomplete",
                subject=personal.subject,
                text_body=personal.text_body,
                html_body=personal.html_body,
            )
    return created
