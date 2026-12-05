"""Run sprint progress, worksheet edits and the daily summary as the real database roles."""

import os
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from psycopg.types.json import Jsonb

TITLE = "Implement webhook validation ST 05/05 HRS 12/10 (Maya) 06/08 (Renu)"


def seed(conn, start):
    prefix = uuid4().hex[:12]

    def insert(query, args):
        return conn.execute(query + " RETURNING id", args).fetchone()[0]

    # Roles and their permissions belong to an organisation; reuse the seeded one.
    organisation = conn.execute(
        "SELECT organisation_id FROM people.roles WHERE code='MANAGER' LIMIT 1"
    ).fetchone()[0]
    department = insert(
        """INSERT INTO people.org_units (kind,code,name,status,organisation_id)
        VALUES ('department',%s,'Sprint test','active',%s)""",
        (prefix, organisation),
    )
    project = insert(
        """INSERT INTO people.projects (department_id,code,name,status,timezone,organisation_id)
        VALUES (%s,%s,'Flow','active','UTC',%s)""",
        (department, prefix, organisation),
    )
    users = {}
    for name in ("Lead", "Maya", "Renu"):
        users[name] = insert(
            """INSERT INTO people.users (employee_no,display_name,status,email,organisation_id)
            VALUES (%s,%s,'active',%s,%s)""",
            (f"{prefix}-{name}", name, f"{name.lower()}-{prefix}@example.com", organisation),
        )
    joined = datetime.combine(start - timedelta(days=7), datetime.min.time(), UTC)
    for name, code in (("Lead", "MANAGER"), ("Maya", "EMPLOYEE"), ("Renu", "EMPLOYEE")):
        role = conn.execute(
            "SELECT id FROM people.roles WHERE code=%s AND organisation_id=%s",
            (code, organisation),
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO people.user_roles (user_id,role_id,valid_from,organisation_id)
            VALUES (%s,%s,%s,%s)""",
            (users[name], role, joined, organisation),
        )
    for user in users.values():
        conn.execute(
            """INSERT INTO people.memberships (user_id,unit_id,unit_kind,role,valid_from,actor_id,
            organisation_id) VALUES (%s,%s,'department','member',%s,%s,%s)""",
            (user, department, joined, users["Lead"], organisation),
        )
    for name, role in (("Lead", "manager"), ("Maya", "member"), ("Renu", "member")):
        conn.execute(
            """INSERT INTO people.memberships (user_id,project_id,role,valid_from,actor_id,organisation_id)
            VALUES (%s,%s,%s,%s,%s,%s)""",
            (users[name], project, role, joined, users["Lead"], organisation),
        )
    sprint = insert(
        """INSERT INTO work.sprints (project_id,name,start_date,end_date,state,started_at,capacity_rules)
        VALUES (%s,'MS 225',%s,%s,'active',%s,%s)""",
        (
            project,
            start,
            start + timedelta(days=13),
            joined,
            Jsonb(
                {
                    "working_days": 10,
                    "holidays": 0,
                    "activity_days": {
                        "estimation": 0.5,
                        "release": 0.5,
                        "pr": 1.5,
                        "training": 0.5,
                    },
                }
            ),
        ),
    )
    stale = datetime(2026, 11, 30, 9, tzinfo=UTC)
    items = {}
    for key, title, status, owners in (
        ("shared", TITLE, "in_progress", ("Maya", "Renu")),
        ("done", "Basehook validation", "done", ("Maya",)),
    ):
        items[key] = insert(
            """INSERT INTO work.work_items (project_id,kind,title,status,creator_id,updated_at)
            VALUES (%s,'ticket',%s,%s,%s,%s)""",
            (project, title, status, users["Lead"], stale),
        )
        conn.execute(
            """INSERT INTO work.sprint_items (sprint_id,item_id,project_id,added_at,initial_minutes,
            remaining_minutes) VALUES (%s,%s,%s,%s,480,480)""",
            (sprint, items[key], project, joined),
        )
        for owner in owners:
            conn.execute(
                """INSERT INTO work.work_assignments (item_id,user_id,assigned_by,valid_from)
                VALUES (%s,%s,%s,%s)""",
                (items[key], users[owner], users["Lead"], joined),
            )
    connection = insert(
        """INSERT INTO integration.connections (provider,account_key,secret_ref,state)
        VALUES ('github',%s,'test','active')""",
        (prefix,),
    )
    conn.execute(
        """INSERT INTO integration.external_records (connection_id,kind,external_id,project_id,item_id,
        title,issue_number,provider_updated_at,synced_at,sprint_facts)
        VALUES (%s,'issue','801',%s,%s,%s,42,%s,now(),%s)""",
        (
            connection,
            project,
            items["shared"],
            TITLE,
            stale,
            Jsonb(
                {
                    "assignees": [
                        {"id": 501, "login": "maya-dev"},
                        {"id": 502, "login": "renu-dev"},
                    ],
                    "labels": ["high-priority"],
                }
            ),
        ),
    )
    for name, github in (("Maya", 501), ("Renu", 502)):
        conn.execute(
            "INSERT INTO integration.github_users (user_id,github_id,login) VALUES (%s,%s,%s)",
            (users[name], github, f"{name.lower()}-dev"),
        )
    return {
        "organisation": organisation,
        "project": project,
        "sprint": sprint,
        "users": users,
        "items": items,
    }


def actor(data, name, role):
    return SimpleNamespace(
        user_id=data["users"][name],
        roles={role},
        organisation_id=data["organisation"],
        permissions={"report.read", "work.read", "work.write", "project.manage"},
    )


def test_sprint_progress_sheet_and_summary_with_database_roles(monkeypatch):
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")

    import psycopg

    from app.relational_sprint_operations import worksheet_data
    from app.relational_work import row
    from app.sprint_progress import progress
    from app.sprint_sheet import MemberPlan, apply_member_plan

    # Thursday inside the sprint; the sprint started on the Monday before.
    now = datetime(2026, 12, 3, 20, tzinfo=UTC)
    with psycopg.connect(dsn) as conn:
        data = seed(conn, date(2026, 11, 30))
        conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
        conn.execute("SET LOCAL ROLE acuity_api")
        lead = actor(data, "Lead", "MANAGER")
        maya = actor(data, "Maya", "EMPLOYEE")
        sprint = row(conn, "SELECT * FROM work.sprints WHERE id=%s", (data["sprint"],))
        project = row(conn, "SELECT * FROM people.projects WHERE id=%s", (data["project"],))

        sheet = worksheet_data(conn, lead, sprint, project)["sheet"]
        assert sheet["config"]["dev_days"] == 7
        members = {v["display_name"]: v for v in sheet["members"]}
        assert members["Maya"]["available_minutes"] == 56 * 60
        assert members["Maya"]["burned_minutes"] == 12 * 60
        assert members["Renu"]["estimated_minutes"] == 8 * 60
        assert [
            (v["owner"], v["burned_minutes"]) for v in sheet["rows"] if v["github_issue_number"]
        ] == [
            ("Maya", 720),
            ("Renu", 360),
        ]

        # Employees edit their own leave; bandwidth and other people's rows are managers' work.
        apply_member_plan(
            conn, maya, data["sprint"], data["users"]["Maya"], MemberPlan(planned_leave_days=2)
        )
        for payload, target in (
            (MemberPlan(bandwidth_percent=50), "Maya"),
            (MemberPlan(planned_leave_days=1), "Renu"),
        ):
            with pytest.raises(HTTPException) as denied:
                apply_member_plan(conn, maya, data["sprint"], data["users"][target], payload)
            assert denied.value.status_code == 403
        apply_member_plan(
            conn,
            lead,
            data["sprint"],
            data["users"]["Renu"],
            MemberPlan(bandwidth_percent=90, unplanned_leave_days=1),
        )
        sheet = worksheet_data(conn, lead, sprint, project)["sheet"]
        members = {v["display_name"]: v for v in sheet["members"]}
        assert members["Maya"]["available_minutes"] == 40 * 60
        assert members["Renu"]["available_minutes"] == round(6 * 8 * 0.9) * 60

        [managed] = progress(conn, lead, now=now)
        assert {v["name"] for v in managed["members"]} == {"Maya", "Renu"}
        assert [v["title"] for v in managed["attention"]] == [
            "Implement webhook validation ST 05/05"
        ]
        # 18 h burned against 18 h estimated across both assignees: only the update is late.
        assert managed["attention"][0]["flags"] == ["stale"]

        [own] = progress(conn, maya, now=now)
        assert len(own["consolidated"]) == 2
        assert [m["name"] for m in own["members"]] == ["Maya"]
        shared = next(v for v in own["tickets"] if v["github_issue_number"] == 42)
        assert (shared["burned_minutes"], shared["estimated_minutes"]) == (720, 600)
        assert shared["flags"] == ["over_estimate", "stale"]
        assert worksheet_data(conn, maya, sprint, project)["sheet"]["members"][0][
            "display_name"
        ] == ("Maya")

        conn.execute("RESET ROLE")
        conn.execute("SET LOCAL ROLE acuity_worker")
        monkeypatch.setattr("app.sprint_delivery.mail_enabled", lambda _: True)
        from app.sprint_delivery import enqueue_sprint_summaries

        config = SimpleNamespace(sprint_teams_webhooks=None, sprint_summary_hour=19)
        assert enqueue_sprint_summaries(conn, now, config) >= 1
        conn.execute("RESET ROLE")
        payload = conn.execute(
            "SELECT payload FROM ops.jobs WHERE dedupe_key=%s",
            (f"sprint-summary:{data['sprint']}:2026-12-03",),
        ).fetchone()[0]
        [recipient] = payload["recipients"]
        assert recipient.startswith("lead-") and recipient.endswith("@example.com")
        assert "Implement webhook validation" in payload["text_body"]
        assert "Maya" in payload["text_body"] and "Renu" in payload["text_body"]
        conn.rollback()
