"""Project-local check-in reminders and scoped in-app notifications."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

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


def send_due_checkin_reminders(conn: Connection, when: datetime) -> int:
    """Schedule one in-app reminder per project, recipient, and business date."""
    if when.tzinfo is None or when.utcoffset() is None:
        raise ValueError("Check-in reminder time must be timezone-aware")
    inserted = conn.execute(
        """
        WITH settings_at_revision AS (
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
        ), new_notifications AS (
            INSERT INTO ops.notifications (
                recipient_id, policy_id, channel, state, subject, content,
                scheduled_at, sent_at, dedupe_key
            )
            SELECT m.user_id, t.policy_id, 'in_app', 'unread', 'Daily check-in',
                   'Submit today''s check-in for ' || t.name || '.',
                   schedule.scheduled_at,
                   t.at, concat('checkin-reminder:', t.project_id, ':',
                                m.user_id, ':', t.local_at::date)
            FROM local_times AS t
            JOIN people.memberships AS m
                ON m.project_id = t.project_id
                AND m.valid_from <= t.at AND (m.valid_to IS NULL OR m.valid_to > t.at)
            JOIN people.users AS u ON u.id = m.user_id AND u.status = 'active'
            CROSS JOIN LATERAL (
                SELECT (t.local_at::date + t.local_time::time) AT TIME ZONE t.timezone
                    AS scheduled_at
            ) AS schedule
            WHERE t.at >= schedule.scheduled_at
              AND CASE WHEN jsonb_typeof(t.calendar->'weekdays') = 'array'
                    THEN t.calendar->'weekdays'
                         @> to_jsonb(extract(isodow FROM t.local_at)::int)
                    ELSE extract(isodow FROM t.local_at) <= 5 END
              AND NOT coalesce(
                    t.calendar->'holidays' @> to_jsonb(t.local_at::date::text), false
              )
              AND NOT EXISTS (
                  SELECT FROM work.work_entries AS entry
                  WHERE entry.kind = 'checkin' AND entry.user_id = m.user_id
                    AND entry.project_id = t.project_id
                    AND entry.business_date = t.local_at::date
              )
            ON CONFLICT (dedupe_key) DO NOTHING
            RETURNING id, version, recipient_id
        )
        INSERT INTO ops.history (
            entity_kind, entity_id, entity_revision, event_type, occurred_at, after_data
        )
        SELECT 'notification', id, version, 'checkin_reminder_sent', %s,
               jsonb_build_object('recipient_id', recipient_id)
        FROM new_notifications
        """,
        (when, LOCAL_TIME, when),
    )
    return inserted.rowcount
