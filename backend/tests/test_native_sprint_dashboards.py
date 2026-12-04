"""Check dashboard history and unknown values against migrated PostgreSQL views."""

import os
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest


def test_sprint_dashboard_uses_recorded_history_and_latest_snapshot_revision():
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")

    import psycopg

    with psycopg.connect(dsn) as conn:
        prefix = uuid4().hex
        day = date(2026, 12, 2)
        joined = datetime(2026, 12, 1, tzinfo=UTC)
        closed = datetime(2026, 12, 2, 17, tzinfo=UTC)
        changed = datetime(2026, 12, 3, tzinfo=UTC)

        def insert(query, args):
            return conn.execute(query + " RETURNING id", args).fetchone()[0]

        owner = insert(
            """INSERT INTO people.users (employee_no, display_name, status)
               VALUES (%s, 'Dashboard test', 'active')""",
            (prefix,),
        )
        department = insert(
            """INSERT INTO people.org_units (kind, code, name, status)
               VALUES ('department', %s, 'Dashboard test', 'active')""",
            (prefix,),
        )
        project = insert(
            """INSERT INTO people.projects (department_id, code, name, status, timezone)
               VALUES (%s, %s, 'Dashboard test', 'active', 'UTC')""",
            (department, prefix),
        )
        conn.execute(
            """INSERT INTO people.memberships (user_id, unit_id, unit_kind, role, valid_from, actor_id)
               VALUES (%s, %s, 'department', 'member', %s, %s)""",
            (owner, department, joined, owner),
        )
        conn.execute(
            """INSERT INTO people.memberships (user_id, project_id, role, valid_from, valid_to, actor_id)
               VALUES (%s, %s, 'member', %s, %s, %s)""",
            (owner, project, joined, changed, owner),
        )
        sprint = insert(
            """INSERT INTO work.sprints
               (project_id, name, start_date, end_date, state, started_at, closed_at)
               VALUES (%s, 'Dashboard test', %s, %s, 'closed', %s, %s)""",
            (project, joined.date(), day, joined, closed),
        )
        item = insert(
            """INSERT INTO work.work_items (project_id, kind, title, status, creator_id, updated_at)
               VALUES (%s, 'ticket', 'Current title', 'open', %s, %s)""",
            (project, owner, changed),
        )
        conn.execute(
            """INSERT INTO work.sprint_items
               (sprint_id, item_id, project_id, added_at, initial_minutes, remaining_minutes, updated_at)
               VALUES (%s, %s, %s, %s, 45, 0, %s)""",
            (sprint, item, project, joined, joined),
        )
        conn.execute(
            """INSERT INTO work.work_assignments (item_id, user_id, assigned_by, valid_from, valid_to)
               VALUES (%s, %s, %s, %s, %s)""",
            (item, owner, owner, joined, changed),
        )
        conn.execute(
            """INSERT INTO ops.history (entity_kind, entity_id, entity_revision, event_type, occurred_at, after_data)
               VALUES ('work_item', %s, 2, 'updated', %s, '{"title":"Historical title","status":"done"}')""",
            (item, closed),
        )
        conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
        conn.execute("SET LOCAL ROLE acuity_api")
        unknown = conn.execute(
            "SELECT completed_count, capacity_minutes FROM work.v_sprint_overview WHERE sprint_id=%s",
            (sprint,),
        ).fetchone()
        assert unknown == (None, None)
        ticket = conn.execute(
            "SELECT title, status, assignee_ids FROM work.v_sprint_ticket_details WHERE sprint_id=%s",
            (sprint,),
        ).fetchone()
        assert ticket == ("Historical title", "done", [owner])
        member = conn.execute(
            """SELECT user_id, allocated_minutes, logged_minutes, capacity_minutes
               FROM work.v_sprint_member_capacity WHERE sprint_id=%s""",
            (sprint,),
        ).fetchone()
        assert member == (owner, None, None, None)

        for revision, logged in ((1, 10), (2, 25)):
            conn.execute(
                """INSERT INTO work.sprint_snapshots
                   (sprint_id, business_date, scope, revision, completed_count, remaining_minutes,
                    logged_minutes, capacity_minutes, metrics)
                   VALUES (%s, %s, 'project', %s, 1, 0, %s, 45, '{"item_count":1}')""",
                (sprint, day, revision, logged),
            )
        assert conn.execute(
            """SELECT business_date, revision, logged_minutes
               FROM work.v_sprint_burndown_series WHERE sprint_id=%s""",
            (sprint,),
        ).fetchall() == [(day, 2, 25)]
        assert conn.execute(
            "SELECT snapshot_revision, logged_minutes FROM work.v_sprint_overview WHERE sprint_id=%s",
            (sprint,),
        ).fetchone() == (2, 25)
        conn.rollback()
