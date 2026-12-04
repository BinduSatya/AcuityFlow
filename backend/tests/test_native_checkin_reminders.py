"""Verify native check-in reminders using the production worker role grants."""

import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest


@pytest.fixture
def reminder_connection():
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")

    import psycopg

    with psycopg.connect(dsn) as connection:
        assert not connection.execute(
            "SELECT EXISTS (SELECT FROM ops.settings WHERE kind='notification_policy')"
        ).fetchone()[0], "Integration tests require a disposable database without policies"
        yield connection
        connection.rollback()


def test_checkin_reminders_respect_calendar_recipient_eligibility_and_dedupe(reminder_connection):
    from psycopg.types.json import Jsonb

    from app.relational_notifications import send_due_checkin_reminders

    conn = reminder_connection
    prefix = uuid4().hex
    start = datetime(2026, 11, 30, tzinfo=UTC)
    monday = datetime(2026, 12, 7, 12, tzinfo=UTC)
    tuesday_before_due = datetime(2026, 12, 8, 11, tzinfo=UTC)
    tuesday_after_due = datetime(2026, 12, 8, 12, tzinfo=UTC)

    department = conn.execute(
        """
        INSERT INTO people.org_units (kind, code, name, status)
        VALUES ('department', %s, 'Test department', 'active') RETURNING id
        """,
        (prefix,),
    ).fetchone()[0]
    calendar = conn.execute(
        """
        INSERT INTO ops.settings (kind, setting_key, revision, state, config)
        VALUES ('calendar', %s, 1, 'active', %s) RETURNING id
        """,
        (prefix, Jsonb({"weekdays": [1, 2], "holidays": ["2026-12-07"]})),
    ).fetchone()[0]
    project = conn.execute(
        """
        INSERT INTO people.projects (department_id, code, name, status, timezone, calendar_id)
        VALUES (%s, %s, 'Scoped project', 'active', 'Asia/Kolkata', %s) RETURNING id
        """,
        (department, prefix, calendar),
    ).fetchone()[0]
    users = {}
    for account, status in (("due", "active"), ("submitted", "active"), ("disabled", "disabled")):
        users[account] = conn.execute(
            """
            INSERT INTO people.users (employee_no, display_name, status)
            VALUES (%s, %s, %s) RETURNING id
            """,
            (f"{prefix}:{account}", account, status),
        ).fetchone()[0]
        conn.execute(
            """
            INSERT INTO people.memberships (user_id, unit_id, unit_kind, role, valid_from, actor_id)
            VALUES (%s, %s, 'department', 'member', %s, %s)
            """,
            (users[account], department, start, users[account]),
        )
        conn.execute(
            """
            INSERT INTO people.memberships (user_id, project_id, role, valid_from, actor_id)
            VALUES (%s, %s, 'member', %s, %s)
            """,
            (users[account], project, start, users[account]),
        )
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    conn.execute(
        """
        INSERT INTO work.work_entries (kind, user_id, project_id, business_date, state)
        VALUES ('checkin', %s, %s, %s, 'submitted')
        """,
        (users["submitted"], project, tuesday_after_due.date()),
    )
    conn.execute(
        """
        INSERT INTO ops.settings (kind, setting_key, revision, state, config)
        VALUES ('notification_policy', %s, 1, 'active', '{"local_time":"17:00"}')
        """,
        (f"project-checkin:{project}",),
    )
    conn.execute("SET LOCAL ROLE acuity_worker")
    assert send_due_checkin_reminders(conn, monday) == 0
    assert send_due_checkin_reminders(conn, tuesday_before_due) == 0
    assert send_due_checkin_reminders(conn, tuesday_after_due) == 1
    assert send_due_checkin_reminders(conn, tuesday_after_due) == 0
    conn.execute("RESET ROLE")
    notice = conn.execute("""
        SELECT recipient_id, channel, state, scheduled_at, content
        FROM ops.notifications WHERE subject = 'Daily check-in'
    """).fetchall()
    assert notice == [
        (
            users["due"],
            "in_app",
            "unread",
            datetime(2026, 12, 8, 11, 30, tzinfo=UTC),
            "Submit today's check-in for Scoped project.",
        )
    ]
