"""Private in-app reminders for upcoming and missed review deadlines (spec 20.13, 20.15).

Each reminder has a dedupe key that includes the deadline, so a reminder is sent once per
participant, stage and deadline. Extending a deadline produces a fresh reminder. Messages name
the cycle and stage only and never include scores or review content.
"""

import logging
from datetime import datetime

from psycopg import Connection, errors

logger = logging.getLogger(__name__)
DUE_SOON_HOURS = 48

REVIEW_REMINDERS = """
WITH input AS (SELECT %(now)s::timestamptz AS at),
open_reviews AS (
    SELECT r.id, r.employee_id, r.admin_id, r.self_waived_reason, c.name AS cycle_name,
           coalesce(r.self_deadline, c.self_deadline, c.deadline) AS self_due,
           coalesce(r.feedback_deadline, c.feedback_deadline, c.deadline) AS feedback_due,
           coalesce(r.formal_deadline, c.formal_deadline, c.deadline) AS formal_due
    FROM review.reviews r JOIN review.review_cycles c ON c.id = r.cycle_id
    WHERE r.state = 'draft' AND c.state = 'active'
),
candidates AS (
    SELECT o.employee_id AS user_id, o.self_due AS due, 'self' AS stage,
           'Your self-review for ' || o.cycle_name AS label,
           concat('review-reminder:self:', o.id, ':', extract(epoch FROM o.self_due)::bigint)
               AS base_key
    FROM open_reviews o
    WHERE o.self_waived_reason IS NULL AND NOT EXISTS (
        SELECT FROM review.review_submissions s
        WHERE s.review_id = o.id AND s.kind = 'self' AND s.state = 'submitted')
    UNION ALL
    SELECT f.assignee_id, coalesce(f.deadline, o.feedback_due), 'feedback',
           'Manager feedback for ' || employee.display_name || ' (' || o.cycle_name || ')',
           concat('review-reminder:feedback:', f.id, ':',
                  extract(epoch FROM coalesce(f.deadline, o.feedback_due))::bigint)
    FROM open_reviews o
    JOIN review.review_submissions f ON f.review_id = o.id
     AND f.kind = 'feedback' AND f.state = 'draft' AND f.assignee_id IS NOT NULL
    JOIN people.users employee ON employee.id = o.employee_id
    UNION ALL
    SELECT o.admin_id, o.formal_due, 'formal',
           'The formal review for ' || employee.display_name || ' (' || o.cycle_name || ')',
           concat('review-reminder:formal:', o.id, ':', extract(epoch FROM o.formal_due)::bigint)
    FROM open_reviews o JOIN people.users employee ON employee.id = o.employee_id
),
due AS (
    SELECT c.*, c.due <= input.at AS overdue,
           c.base_key || CASE WHEN c.due <= input.at THEN ':overdue' ELSE ':due' END AS key
    FROM candidates c CROSS JOIN input
    WHERE c.due <= input.at + make_interval(hours => %(hours)s)
      -- Only remind about overdue items for a week after the deadline.
      AND c.due > input.at - interval '7 days'
),
messages AS (
    SELECT d.user_id, d.key,
           CASE WHEN d.overdue THEN 'Review deadline missed' ELSE 'Review deadline approaching' END
               AS subject,
           d.label || CASE WHEN d.overdue THEN ' was due ' ELSE ' is due ' END
               || to_char(d.due AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI') || ' UTC.' AS content
    FROM due d
    UNION ALL
    -- Private notice that a published review is ready, without any result details.
    SELECT r.employee_id, concat('review-published:', r.publication_id),
           'Your review is available',
           'Your review for ' || c.name || ' has been published. Open Reviews to read and acknowledge it.'
    FROM review.reviews r JOIN review.review_cycles c ON c.id = r.cycle_id
    WHERE r.publication_id IS NOT NULL AND NOT EXISTS (
        SELECT FROM review.review_submissions a
        WHERE a.review_id = r.id AND a.kind = 'ack' AND a.parent_id = r.publication_id)
),
new_notifications AS (
    INSERT INTO ops.notifications (
        recipient_id, channel, state, subject, content, scheduled_at, sent_at, dedupe_key)
    SELECT m.user_id, 'in_app', 'unread', m.subject, m.content, input.at, input.at, m.key
    FROM messages m CROSS JOIN input
    JOIN people.users u ON u.id = m.user_id AND u.status = 'active'
    ON CONFLICT (dedupe_key) DO NOTHING
    RETURNING id, version, recipient_id
)
INSERT INTO ops.history (
    entity_kind, entity_id, entity_revision, event_type, occurred_at, after_data)
SELECT 'notification', id, version, 'review_reminder_sent', %(now)s,
       jsonb_build_object('recipient_id', recipient_id)
FROM new_notifications
"""


def send_due_review_reminders(conn: Connection, when: datetime) -> int:
    """Insert due review reminders; failures never block the other scheduled reminders."""
    if when.tzinfo is None or when.utcoffset() is None:
        raise ValueError("Review reminder time must be timezone-aware")
    try:
        with conn.transaction():
            return conn.execute(REVIEW_REMINDERS, {"now": when, "hours": DUE_SOON_HOURS}).rowcount
    except (errors.InsufficientPrivilege, errors.UndefinedColumn) as exc:
        logger.warning("Review reminders skipped (%s); apply the latest migration", exc)
        return 0
