"""Acceptance coverage for native review recovery, scoring and publication."""

import os
from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import httpx

from tests.test_native_http import API, call, invite, login, pytestmark  # noqa: F401


def _current(client, path):
    return call(client, "GET", path)


def _start(admin, employee, template, employee_id, deadline, kind="monthly", **stages):
    day = datetime.now(UTC).date().isoformat()
    cycle = call(
        admin,
        "POST",
        "/review-cycles",
        201,
        json={
            "name": f"{kind.capitalize()} acceptance",
            "kind": kind,
            "template_id": template["id"],
            "period_start": day,
            "period_end": day,
            "deadline": deadline.isoformat(),
            "employee_ids": [employee_id],
            **stages,
        },
    )
    review = next(
        row for row in call(employee, "GET", "/reviews") if row["cycle_id"] == cycle["id"]
    )
    return f"/reviews/{review['id']}", cycle["id"]


def _notice_action(client, path, action, **fields):
    return call(
        client,
        "POST",
        path + "/workflow",
        json={
            "version": _current(client, path)["version"],
            "action": action,
            "reason": "Review workflow acceptance",
            **fields,
        },
    )


def _publish(admin, path, formal_id, status=201):
    return call(
        admin,
        "POST",
        path + "/publications",
        status,
        json={
            "version": _current(admin, path)["version"],
            "formal_submission_id": formal_id,
            "rationale": "Verified review evidence",
        },
    )


def _department(admin, tag, people):
    unit = call(
        admin,
        "POST",
        "/org-units",
        201,
        json={"kind": "department", "code": tag, "name": "Review QA"},
    )
    for person in people:
        call(
            admin,
            "POST",
            "/memberships/department",
            201,
            json={"department_id": unit["id"], "user_id": person},
        )
    return unit["id"]


def _managed_project(admin, manager, tag, department_id, manager_id, employee_id):
    project = call(
        admin,
        "POST",
        "/projects",
        201,
        json={
            "name": f"Review project {tag}",
            "department_id": department_id,
            "manager_id": manager_id,
            "code": tag,
            "timezone": "UTC",
        },
    )
    call(
        manager,
        "POST",
        f"/projects/{project['id']}/memberships",
        201,
        json={"user_id": employee_id},
    )
    return project


def test_native_multiple_reviewers_corrections_and_private_exports():
    now = datetime.now(UTC)
    tag = uuid4().hex[:10]
    password = os.environ["ACF_NATIVE_TEST_PASSWORD"]
    with (
        httpx.Client(base_url=API) as admin,
        httpx.Client(base_url=API) as manager_one,
        httpx.Client(base_url=API) as manager_two,
        httpx.Client(base_url=API) as employee,
        httpx.Client(base_url=API) as outsider,
    ):
        login(admin, os.environ["ACF_NATIVE_TEST_EMAIL"], password)
        mid1 = invite(admin, manager_one, tag + "1", "MANAGER", password)
        mid2 = invite(admin, manager_two, tag + "2", "MANAGER", password)
        eid = invite(admin, employee, tag, "EMPLOYEE", password)
        invite(admin, outsider, tag + "x", "EMPLOYEE", password)
        department = _department(admin, tag, [mid1, mid2, eid])
        project1 = _managed_project(admin, manager_one, tag + "1", department, mid1, eid)
        project2 = _managed_project(admin, manager_two, tag + "2", department, mid2, eid)

        template = call(
            admin,
            "POST",
            "/review-templates",
            201,
            json={
                "name": "Structured acceptance",
                "questions": [
                    {"code": "delivery", "prompt": "What shipped?", "scored": True},
                    {
                        "code": "peer_reviews",
                        "prompt": "How many peer reviews?",
                        "kind": "number",
                        "minimum": 0,
                        "allow_na": True,
                        "required": False,
                    },
                ],
                "scoring": {
                    "mode": "manager_average",
                    "min": 0,
                    "max": 5,
                    "missing": "require",
                    "manager_weights": {mid1: 3, mid2: 1},
                    "bands": [{"label": "Strong", "min": 3.5}],
                },
            },
        )
        path, cycle_id = _start(
            admin, employee, template, eid, now + timedelta(days=2), "semiannual"
        )
        call(outsider, "GET", path, 404)
        options = call(admin, "GET", path + "/reviewer-options")
        assert {(entry["project_id"], entry["assignee_id"]) for entry in options} == {
            (project1["id"], mid1),
            (project2["id"], mid2),
        }
        call(manager_one, "GET", path + "/reviewer-options", 403)
        goal = call(
            employee,
            "POST",
            path + "/goals",
            201,
            json={"objective": "Improve peer reviews", "target": "One documented improvement"},
        )
        goal_path = path + f"/goals/{goal['id']}"
        changed_goal = call(
            employee,
            "PATCH",
            goal_path,
            json={"version": goal["version"], "progress": 50, "note": "First draft reviewed"},
        )
        assert len(changed_goal["history"]) == 2
        call(outsider, "GET", path + "/goals", 404)
        call(
            employee,
            "POST",
            path + "/self",
            201,
            json={
                "draft": True,
                "answers": {"peer_reviews": 0},
            },
        )
        assert any(
            row["kind"] == "self"
            and row["state"] == "draft"
            and row["answers"]["peer_reviews"] == 0
            for row in _current(employee, path)["submissions"]
        )
        call(
            employee,
            "POST",
            path + "/self",
            201,
            json={
                "answers": {"delivery": "Completed the agreed work", "peer_reviews": 0},
                "scores": {"delivery": 5},
            },
        )
        feedback_ids = []
        for manager, project, value in [(manager_one, project1, 4), (manager_two, project2, 2)]:
            feedback = next(
                row for row in _current(manager, path)["submissions"] if row["kind"] == "feedback"
            )
            assert feedback["project_id"] == project["id"]
            feedback_ids.append(feedback["id"])
            route = path + f"/feedback/{feedback['id']}"
            call(manager, "PUT", route, json={"draft": True, "answers": {"peer_reviews": None}})
            assert (
                next(
                    row
                    for row in _current(manager, path)["submissions"]
                    if row["id"] == feedback["id"]
                )["answers"]["peer_reviews"]
                is None
            )
            call(
                manager,
                "PUT",
                route,
                json={
                    "answers": {"delivery": "Verified project delivery", "peer_reviews": None},
                    "scores": {"delivery": value},
                },
            )
        assert feedback_ids[0] != feedback_ids[1]

        formal = {"answers": {"delivery": "Reviewed both contributions"}}
        first_formal = call(admin, "POST", path + "/formal", 201, json=formal)
        current_formal = call(admin, "POST", path + "/formal", 201, json=formal)
        _publish(admin, path, first_formal["id"], 409)
        first_publication = _publish(admin, path, current_formal["id"])["publication"]
        assert first_publication["scores"]["weighted_score"] == 3.5
        assert first_publication["scores"]["rating_band"] == "Strong"
        assert first_publication["answers"]["goals"][0]["progress"] == 50
        call(
            employee, "PATCH", goal_path, json={"version": changed_goal["version"], "progress": 75}
        )
        frozen = next(
            row
            for row in _current(employee, path)["submissions"]
            if row["id"] == first_publication["id"]
        )
        assert frozen["answers"]["goals"][0]["progress"] == 50
        updated_formal = call(admin, "POST", path + "/formal", 201, json=formal)
        correction = _publish(admin, path, updated_formal["id"])["publication"]
        call(
            employee,
            "POST",
            path + "/acknowledgments",
            409,
            json={"publication_id": first_publication["id"]},
        )
        call(
            employee,
            "POST",
            path + "/acknowledgments",
            201,
            json={"publication_id": correction["id"]},
        )
        assert correction["id"] in _current(employee, path)["acknowledged_publication_ids"]

        if os.getenv("ACF_NATIVE_TEST_S3") == "true":
            for file_format, signature in [("pdf", b"%PDF"), ("docx", b"PK"), ("xlsx", b"PK")]:
                exported = call(
                    employee,
                    "POST",
                    path + f"/publications/{correction['id']}/exports",
                    201,
                    json={"format": file_format},
                )
                download = f"/review-files/{exported['id']}/download"
                assert call(employee, "GET", download).content.startswith(signature)
                call(outsider, "GET", download, 404)
            cycle_export = call(
                admin,
                "POST",
                f"/review-cycles/{cycle_id}/exports",
                201,
                json={"format": "xlsx", "review_ids": [path.split("/")[-1]]},
            )
            download = f"/review-files/{cycle_export['id']}/download"
            assert call(admin, "GET", download).content.startswith(b"PK")
            call(employee, "GET", download, 404)


def test_native_missing_reviewer_and_self_require_explicit_resolution():
    tag = uuid4().hex[:10]
    now = datetime.now(UTC)
    password = os.environ["ACF_NATIVE_TEST_PASSWORD"]
    with httpx.Client(base_url=API) as admin, httpx.Client(base_url=API) as employee:
        login(admin, os.environ["ACF_NATIVE_TEST_EMAIL"], password)
        eid = invite(admin, employee, tag, "EMPLOYEE", password)
        template = call(
            admin,
            "POST",
            "/review-templates",
            201,
            json={
                "name": "Review exception acceptance",
                "questions": [{"code": "work", "prompt": "Work"}],
            },
        )
        path, _ = _start(admin, employee, template, eid, now + timedelta(days=2))
        assert _current(admin, path)["missing_reviewer"]
        formal = call(admin, "POST", path + "/formal", 201, json={"answers": {"work": "Reviewed"}})
        _publish(admin, path, formal["id"], 409)
        _notice_action(admin, path, "waive_feedback")
        _publish(admin, path, formal["id"], 409)
        _notice_action(admin, path, "waive_self")
        _publish(admin, path, formal["id"])


def test_native_expired_feedback_can_be_extended_and_returned():
    tag = uuid4().hex[:10]
    password = os.environ["ACF_NATIVE_TEST_PASSWORD"]
    with (
        httpx.Client(base_url=API) as admin,
        httpx.Client(base_url=API) as manager,
        httpx.Client(base_url=API) as employee,
    ):
        login(admin, os.environ["ACF_NATIVE_TEST_EMAIL"], password)
        mid = invite(admin, manager, tag, "MANAGER", password)
        eid = invite(admin, employee, tag, "EMPLOYEE", password)
        department = _department(admin, tag, [mid, eid])
        _managed_project(admin, manager, tag, department, mid, eid)
        template = call(
            admin,
            "POST",
            "/review-templates",
            201,
            json={"name": "Feedback reopening", "questions": [{"code": "work", "prompt": "Work"}]},
        )
        now = datetime.now(UTC)
        expiry = now + timedelta(seconds=3)
        path, _ = _start(
            admin,
            employee,
            template,
            eid,
            now + timedelta(days=2),
            self_deadline=(now + timedelta(seconds=2)).isoformat(),
            feedback_deadline=expiry.isoformat(),
        )
        answer = {"answers": {"work": "Completed the agreed work"}}
        call(employee, "POST", path + "/self", 201, json=answer)
        pending = next(
            row for row in _current(manager, path)["submissions"] if row["kind"] == "feedback"
        )
        route = path + f"/feedback/{pending['id']}"
        sleep(max(0, (expiry - datetime.now(UTC)).total_seconds()) + 0.05)
        call(manager, "PUT", route, 409, json=answer)
        formal = call(admin, "POST", path + "/formal", 201, json=answer)
        _publish(admin, path, formal["id"], 409)
        _notice_action(
            admin, path, "extend", stage="feedback", deadline=(now + timedelta(days=1)).isoformat()
        )
        call(manager, "PUT", route, json=answer)
        _notice_action(admin, path, "return_feedback", submission_id=pending["id"])
        _publish(admin, path, formal["id"], 409)
        returned = next(
            row
            for row in _current(manager, path)["submissions"]
            if row["kind"] == "feedback" and row["state"] == "draft"
        )
        assert returned["id"] != pending["id"]
        call(manager, "PUT", path + f"/feedback/{returned['id']}", json=answer)
        formal = call(admin, "POST", path + "/formal", 201, json=answer)
        _publish(admin, path, formal["id"])
