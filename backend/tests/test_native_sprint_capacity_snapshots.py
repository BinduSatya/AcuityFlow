"""Integration checks for native sprint snapshots and approved leave deductions."""

import os
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest


class ScriptedConnection:
    def __init__(self, results):
        self.results = iter(results)

    def execute(self, *_):
        return self

    def fetchall(self):
        return next(self.results)


def test_leave_capacity_is_proportional_for_company_leave_and_project_scoped():
    from app.native_sprint_snapshots import capacity_after_approved_leave

    person, project_one, project_two, sprint_one, sprint_two = range(5)
    start, end, leave_day = date(2026, 12, 1), date(2026, 12, 5), date(2026, 12, 2)
    sprints = [
        (sprint_one, project_one, start, end),
        (sprint_two, project_two, start, end),
    ]
    allocations = [(sprint_one, person, 1000), (sprint_two, person, 1000)]

    def capture(leave_project):
        return ScriptedConnection([sprints, allocations, [(person, leave_day, leave_project, 480)]])

    assert (
        capacity_after_approved_leave(
            capture(None), {"id": sprint_one, "start_date": start, "end_date": end}
        )
        == 760
    )
    assert (
        capacity_after_approved_leave(
            capture(None), {"id": sprint_two, "start_date": start, "end_date": end}
        )
        == 760
    )
    assert (
        capacity_after_approved_leave(
            capture(project_one), {"id": sprint_one, "start_date": start, "end_date": end}
        )
        == 520
    )
    assert (
        capacity_after_approved_leave(
            capture(project_one), {"id": sprint_two, "start_date": start, "end_date": end}
        )
        == 1000
    )


def test_native_snapshot_versions_and_leave_is_allocated_once_across_projects():
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")

    import psycopg

    from app.native_sprint_snapshots import (
        capacity_after_approved_leave,
        capture_daily_sprint_snapshots,
    )

    with psycopg.connect(dsn) as conn:
        prefix = uuid4().hex

        def insert(query, args):
            return conn.execute(query + " RETURNING id", args).fetchone()[0]

        user_id = insert(
            "INSERT INTO people.users (employee_no, display_name, status) VALUES (%s,%s,'active')",
            (prefix, "Snapshot test"),
        )
        department_id = insert(
            "INSERT INTO people.org_units (kind,code,name,status) VALUES ('department',%s,%s,'active')",
            (prefix, "Snapshot test"),
        )
        project_ids = [
            insert(
                """INSERT INTO people.projects (department_id,code,name,status,timezone)
                   VALUES (%s,%s,%s,'active','UTC')""",
                (department_id, f"{prefix}-{index}", f"Snapshot project {index}"),
            )
            for index in (1, 2)
        ]
        start, end = date(2026, 12, 1), date(2026, 12, 5)
        sprint_ids = [
            insert(
                """INSERT INTO work.sprints (project_id,name,start_date,end_date,state)
                   VALUES (%s,%s,%s,%s,'active')""",
                (project_id, f"Snapshot sprint {index}", start, end),
            )
            for index, project_id in enumerate(project_ids)
        ]
        for sprint_id, project_id in zip(sprint_ids, project_ids, strict=True):
            conn.execute(
                """INSERT INTO work.work_entries
                   (kind,user_id,project_id,sprint_id,business_date,minutes,state)
                   VALUES ('allocation',%s,%s,%s,%s,1000,'approved')""",
                (user_id, project_id, sprint_id, start),
            )
        conn.execute(
            """INSERT INTO work.work_entries
               (kind,user_id,business_date,minutes,state)
               VALUES ('leave',%s,%s,480,'approved')""",
            (user_id, date(2026, 12, 2)),
        )
        first_capacity = capacity_after_approved_leave(
            conn,
            {"id": sprint_ids[0], "start_date": start, "end_date": end},
        )
        second_capacity = capacity_after_approved_leave(
            conn,
            {"id": sprint_ids[1], "start_date": start, "end_date": end},
        )
        assert first_capacity == 760
        assert second_capacity == 760
        assert first_capacity + second_capacity == 2000 - 480

        item_id = insert(
            """INSERT INTO work.work_items (project_id,kind,title,status,creator_id)
               VALUES (%s,'ticket','Snapshot task','open',%s)""",
            (project_ids[0], user_id),
        )
        conn.execute(
            """INSERT INTO work.sprint_items
               (sprint_id,item_id,project_id,added_at,initial_minutes,remaining_minutes)
               VALUES (%s,%s,%s,now(),240,240)""",
            (sprint_ids[0], item_id, project_ids[0]),
        )
        when = datetime(2026, 12, 2, 18, tzinfo=UTC)
        assert capture_daily_sprint_snapshots(conn, when) == 2
        assert capture_daily_sprint_snapshots(conn, when) == 0
        conn.execute(
            "UPDATE work.sprint_items SET remaining_minutes=0 WHERE sprint_id=%s", (sprint_ids[0],)
        )
        conn.execute("UPDATE work.work_items SET status='done' WHERE id=%s", (item_id,))
        assert capture_daily_sprint_snapshots(conn, when) == 1
        assert conn.execute(
            """SELECT revision, completed_count, remaining_minutes, capacity_minutes
               FROM work.sprint_snapshots WHERE sprint_id=%s AND business_date=%s
               ORDER BY revision""",
            (sprint_ids[0], date(2026, 12, 2)),
        ).fetchall() == [(1, 0, 240, 760), (2, 1, 0, 760)]
        conn.execute(
            "UPDATE work.work_entries SET state='cancelled' WHERE user_id=%s AND kind='leave'",
            (user_id,),
        )
        assert (
            capacity_after_approved_leave(
                conn, {"id": sprint_ids[0], "start_date": start, "end_date": end}
            )
            == 1000
        )
        conn.rollback()
