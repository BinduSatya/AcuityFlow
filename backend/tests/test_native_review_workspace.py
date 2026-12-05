"""Acceptance coverage for role-scoped review views, eligibility, goals and AI suggestions."""

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx

from tests.test_native_http import API, call, invite, login, pytestmark  # noqa: F401
from tests.test_native_review_workflow import _department, _managed_project, _start

PRIVATE_KEYS = {"publication_id", "can_publish", "answers", "scores", "submissions"}


def test_native_review_workspace_roles():
    now = datetime.now(UTC)
    tag = uuid4().hex[:10]
    password = os.environ["ACF_NATIVE_TEST_PASSWORD"]
    with (
        httpx.Client(base_url=API) as admin,
        httpx.Client(base_url=API) as manager,
        httpx.Client(base_url=API) as employee,
        httpx.Client(base_url=API) as outsider,
    ):
        login(admin, os.environ["ACF_NATIVE_TEST_EMAIL"], password)
        mid = invite(admin, manager, tag + "m", "MANAGER", password)
        eid = invite(admin, employee, tag, "EMPLOYEE", password)
        oid = invite(admin, outsider, tag + "x", "EMPLOYEE", password)
        department = _department(admin, tag, [mid, eid])
        _managed_project(admin, manager, tag, department, mid, eid)

        # Template applicability selects only the department's employees (14.03, 15.03).
        template = call(
            admin,
            "POST",
            "/review-templates",
            201,
            json={
                "name": "Department review",
                "questions": [{"code": "delivery", "prompt": "What shipped?", "scored": True}],
                "applicability": {"department_ids": [department]},
            },
        )
        assert template["applicability"]["department_ids"] == [department]
        day = now.date().isoformat()
        eligible = call(
            admin,
            "GET",
            f"/review-templates/{template['id']}/eligible-employees"
            f"?period_start={day}&period_end={day}",
        )
        ids = {person["user_id"] for person in eligible["employees"]}
        assert eid in ids and oid not in ids
        call(
            manager,
            "GET",
            f"/review-templates/{template['id']}/eligible-employees"
            f"?period_start={day}&period_end={day}",
            403,
        )
        call(
            admin,
            "POST",
            "/review-templates",
            422,
            json={
                "name": "Bad applicability",
                "questions": [{"code": "q", "prompt": "Q?"}],
                "applicability": {"designation_ids": [department]},
            },
        )

        path, cycle_id = _start(admin, employee, template, eid, now + timedelta(days=2))
        review_id = path.rsplit("/", 1)[1]

        # Managers see stage progress for their reports but no review content (15.22, 15.24).
        team = call(manager, "GET", "/review-team-progress")
        row = next(item for item in team if item["id"] == review_id)
        assert row["stage"] == "self" and row["employee_id"] == eid
        assert row["my_feedback_total"] == 1 and row["my_feedback_pending"] == 1
        assert not PRIVATE_KEYS & row.keys()
        call(employee, "GET", "/review-team-progress", 403)
        assert all(item["employee_id"] != oid for item in team)

        # Goals: a manager sets a cycle-linked goal for a report; the employee updates it (16.x).
        owners = call(manager, "GET", "/goal-owners")
        assert {eid, mid} <= {person["user_id"] for person in owners}
        goal = call(
            manager,
            "POST",
            "/goals",
            201,
            json={
                "employee_id": eid,
                "cycle_id": cycle_id,
                "objective": "Reduce review turnaround",
                "target": "Under two days",
            },
        )
        call(
            manager,
            "POST",
            "/goals",
            404,
            json={"employee_id": oid, "objective": "Out of scope", "target": "None"},
        )
        mine = call(employee, "GET", "/goals")
        listed = next(item for item in mine if item["id"] == goal["id"])
        assert listed["cycle_id"] == cycle_id and listed["created_by_name"]
        assert any(item["id"] == goal["id"] for item in call(manager, "GET", "/goals?scope=team"))
        assert all(item["id"] != goal["id"] for item in call(outsider, "GET", "/goals"))
        call(
            outsider,
            "PATCH",
            f"/goals/{goal['id']}",
            404,
            json={"version": goal["version"], "progress": 10},
        )
        updated = call(
            employee,
            "PATCH",
            f"/goals/{goal['id']}",
            json={"version": goal["version"], "progress": 40, "note": "Halfway"},
        )
        assert len(updated["history"]) == 2
        assert any(item["id"] == goal["id"] for item in call(employee, "GET", path + "/goals"))

        # AI suggestions are proposals with a recorded human decision (17.07-17.13).
        suggestion = call(
            employee,
            "POST",
            path + "/ai-suggestions",
            201,
            json={"question_code": "delivery", "kind": "self"},
        )
        assert suggestion["source"] in {"rules", "bedrock"} and suggestion["score"] is None
        call(
            outsider,
            "POST",
            path + "/ai-suggestions",
            404,
            json={"question_code": "delivery", "kind": "self"},
        )
        call(
            employee,
            "POST",
            path + "/ai-suggestions",
            404,
            json={"question_code": "delivery", "kind": "formal"},
        )
        decided = call(
            employee,
            "POST",
            path + f"/ai-suggestions/{suggestion['id']}/decision",
            json={"decision": "rejected"},
        )
        assert decided["state"] == "rejected"
        call(
            employee,
            "POST",
            path + f"/ai-suggestions/{suggestion['id']}/decision",
            409,
            json={"decision": "accepted", "used_text": True},
        )
        history = call(employee, "GET", path + "/ai-suggestions?question_code=delivery")
        assert history[0]["id"] == suggestion["id"]
        assert call(admin, "GET", path + "/ai-suggestions") == []
