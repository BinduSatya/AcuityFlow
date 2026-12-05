"""Integration coverage against a disposable Compose API with a bootstrapped Admin."""

import hmac
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import uuid4

import httpx
import pytest
from PIL import Image

API = os.getenv("ACF_NATIVE_TEST_URL")
pytestmark = pytest.mark.skipif(API is None, reason="Requires a disposable native HTTP deployment")


def call(client, method, path, expected=200, **kwargs):
    headers = kwargs.pop("headers", {})
    if client.cookies.get("af_native_csrf"):
        headers.setdefault("X-CSRF-Token", client.cookies["af_native_csrf"])
    response = client.request(method, path, headers=headers, **kwargs)
    assert response.status_code == expected, (
        method,
        path,
        response.status_code,
        response.text[:200],
    )
    return (
        response.json() if response.headers.get("content-type") == "application/json" else response
    )


def login(client, email, password):
    return call(client, "POST", "/auth/login", json={"email": email, "password": password})


def invite(admin, client, tag, role, password):
    email = f"{role.lower()}-{tag}@example.test"
    invitation = call(
        admin,
        "POST",
        "/invitations",
        201,
        json={
            "email": email,
            "employee_no": f"{role}-{tag}",
            "display_name": f"Test {role}",
            "role_code": role,
            "reason": "Isolated HTTP verification",
        },
    )
    acceptance = {"token": invitation["invitationToken"], "password": password}
    call(client, "POST", "/invitations/accept", json=acceptance)
    assert login(client, email, password)["userId"] == invitation["userId"]
    return invitation["userId"]


def verify_ticket_management(manager, employee, outsider, project_path, sprint_path, outsider_id):
    categories = call(employee, "GET", "/work-item-categories")
    category = next(value for value in categories if value["setting_key"] == "development")
    collection = project_path + "/work-items"
    ticket = call(
        employee,
        "POST",
        collection,
        201,
        json={
            "title": "Planning check",
            "requirements": "Implement validation",
            "acceptance_criteria": "Reject invalid edges",
            "estimate_minutes": 60,
            "priority": "high",
            "severity": "moderate",
            "category_id": category["id"],
        },
    )
    path = f"/work-items/{ticket['id']}"
    assert call(employee, "GET", path)["assignee_ids"] == []
    call(manager, "POST", path + "/assignments", 422, json={"user_id": outsider_id})
    employee_id = call(employee, "GET", "/me")["userId"]
    manager_id = call(manager, "GET", "/me")["userId"]
    assignment = call(manager, "POST", path + "/assignments", 201, json={"user_id": employee_id})
    call(manager, "POST", path + "/assignments", 201, json={"user_id": manager_id})
    assert call(employee, "GET", path)["assignee_ids"] == [employee_id, manager_id]
    call(manager, "DELETE", path + f"/assignments/{assignment['id']}")
    details = call(employee, "GET", path)
    assert details["assignee_ids"] == [manager_id]
    assert any(a["id"] == assignment["id"] and a["valid_to"] for a in details["assignments"])

    blocker = call(manager, "POST", collection, 201, json={"title": "Blocking task"})
    blocker_path = f"/work-items/{blocker['id']}"
    dependency = call(
        manager,
        "POST",
        path + "/links",
        201,
        json={"related_id": blocker["id"], "kind": "depends_on"},
    )
    call(
        manager,
        "POST",
        blocker_path + "/links",
        409,
        json={
            "related_id": ticket["id"],
            "kind": "depends_on",
        },
    )
    assert call(employee, "GET", path)["blocked_by_ids"] == [blocker["id"]]
    blocker = call(
        manager, "PATCH", blocker_path, json={"status": "done", "version": blocker["version"]}
    )
    call(
        manager,
        "PATCH",
        blocker_path,
        422,
        json={"status": "blocked", "version": blocker["version"]},
    )
    assert call(employee, "GET", path)["blocked_by_ids"] == []
    call(manager, "DELETE", path + f"/links/{dependency['id']}", 204)
    assert call(employee, "GET", path)["links"] == []

    first = call(manager, "POST", collection, 201, json={"title": "Concurrent edge A"})
    second = call(manager, "POST", collection, 201, json={"title": "Concurrent edge B"})

    def add_edge(source, target):
        return manager.post(
            f"/work-items/{source['id']}/links",
            json={"related_id": target["id"], "kind": "depends_on"},
            headers={"X-CSRF-Token": manager.cookies["af_native_csrf"]},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        forward = executor.submit(add_edge, first, second)
        reverse = executor.submit(add_edge, second, first)
        assert sorted((forward.result(), reverse.result())) == [201, 409]

    call(
        manager,
        "POST",
        sprint_path + "/items",
        201,
        json={"item_id": ticket["id"], "initial_minutes": 60},
    )
    ticket = call(
        employee, "PATCH", path, json={"estimate_minutes": 90, "version": ticket["version"]}
    )
    ticket = call(
        employee,
        "PUT",
        path + "/remaining",
        json={"remaining_minutes": 30, "version": ticket["version"]},
    )
    assert ticket["baseline_estimate_minutes"] == 60
    assert ticket["acceptance_criteria"] == "Reject invalid edges"
    assert ticket["remaining_minutes"] == 30
    report = call(manager, "GET", sprint_path + "/dashboard/tickets")
    record = next(value for value in report if value["item_id"] == ticket["id"])
    assert (record["initial_minutes"], record["remaining_minutes"], record["priority"]) == (
        60,
        30,
        "high",
    )
    assert call(manager, "GET", sprint_path + "/dashboard/burndown")[0]["remaining_minutes"] == 30
    assert all(
        value["item_id"] != ticket["id"]
        for value in call(employee, "GET", sprint_path + "/dashboard/tickets")
    )
    call(outsider, "GET", path + "/history", 404)
    history = call(employee, "GET", path + "/history")
    assert {"created", "ended", "updated", "remaining_updated"} <= {
        h["event_type"] for h in history
    }

    call(manager, "POST", path + "/archive", json={"version": ticket["version"]})
    assert all(value["id"] != ticket["id"] for value in call(employee, "GET", collection))
    assert any(
        value["id"] == ticket["id"]
        for value in call(employee, "GET", collection + "?archived=true")
    )
    assert call(employee, "GET", path)["archived_at"]
    assert any(
        value["item_id"] == ticket["id"]
        for value in call(manager, "GET", sprint_path + "/dashboard/tickets")
    )


def verify_sprint_operations(manager, employee, project_path, source_path):
    monday = datetime.now(UTC).date()
    monday += timedelta(days=(7 - monday.weekday()) % 7)
    start = monday.isoformat()
    tuesday = (monday + timedelta(days=1)).isoformat()
    next_week = (monday + timedelta(days=7)).isoformat()
    collection = project_path + "/sprints"
    config = {
        "name": "Operations sprint",
        "start_date": start,
        "end_date": tuesday,
        "goal": "Verify scope",
    }
    call(manager, "POST", collection, 422, json={**config, "start_date": next_week})
    sprint = call(manager, "POST", collection, 201, json=config)
    target = call(
        manager,
        "POST",
        collection,
        201,
        json={"name": "Carry destination", "start_date": next_week, "end_date": next_week},
    )
    path = f"/sprints/{sprint['id']}"
    target_path = f"/sprints/{target['id']}"
    sprint = call(
        manager, "PUT", path + "/configuration", json={**config, "version": sprint["version"]}
    )
    call(
        manager,
        "POST",
        project_path + "/work-calendar",
        201,
        json={
            "effective_date": start,
            "weekdays": [1, 2, 3, 4, 5],
            "daily_minutes": 420,
            "holidays": [tuesday],
        },
    )
    planned = call(manager, "GET", path + "/worksheet")
    assert planned["working_days"] == 1 and planned["summary"]["capacity_minutes"] > 0
    item = call(
        employee, "POST", project_path + "/work-items", 201, json={"title": "Operations ticket"}
    )
    call(
        manager,
        "POST",
        f"/work-items/{item['id']}/assignments",
        201,
        json={"user_id": call(employee, "GET", "/me")["userId"]},
    )
    first = call(
        manager, "POST", path + "/items", 201, json={"item_id": item["id"], "initial_minutes": 60}
    )
    sprint = call(manager, "PATCH", path, json={"state": "active", "version": sprint["version"]})
    call(manager, "PATCH", target_path, 409, json={"state": "active", "version": target["version"]})
    first = call(
        manager,
        "POST",
        path + f"/items/{first['id']}/estimate",
        json={"version": first["version"], "estimate_minutes": 90},
    )
    assert first["initial_minutes"] == 60
    request = {
        "kind": "worklog",
        "business_date": start,
        "project_id": sprint["project_id"],
        "sprint_id": sprint["id"],
        "item_id": item["id"],
        "minutes": 20,
    }
    entry = call(employee, "POST", "/work-entries", 201, json=request)
    entry_path = f"/work-entries/{entry['id']}"
    call(manager, "PATCH", entry_path + "/decision", 422, json={"state": "rejected", "version": 1})
    rejected = call(
        manager,
        "PATCH",
        entry_path + "/decision",
        json={"state": "rejected", "version": 1, "reason": "Correct the duration"},
    )
    corrected = call(
        employee,
        "POST",
        entry_path + "/resubmit",
        json={
            "version": rejected["version"],
            "business_date": start,
            "minutes": 25,
            "notes": "Corrected effort",
        },
    )
    call(
        manager,
        "PATCH",
        entry_path + "/decision",
        json={"state": "approved", "version": corrected["version"]},
    )
    assert [event["event_type"] for event in call(employee, "GET", entry_path + "/history")] == [
        "approved",
        "resubmitted",
        "rejected",
        "submitted",
    ]
    call(
        employee,
        "POST",
        "/work-entries",
        201,
        json={
            "kind": "attendance",
            "business_date": start,
            "project_id": sprint["project_id"],
            "attendance": "remote",
        },
    )
    call(manager, "PATCH", path, json={"state": "closed", "version": sprint["version"]})
    frozen = call(employee, "GET", path + "/worksheet")
    assert (
        frozen["summary"]["logged_minutes"] == 25 and frozen["tickets"][0]["actual_minutes"] == 25
    )
    team_summary = call(manager, "GET", path + "/worksheet")["summary"]
    assert team_summary["baseline_minutes"] == 60 and team_summary["estimate_minutes"] == 90
    carried = call(
        manager,
        "POST",
        path + f"/items/{first['id']}/carry",
        json={"version": first["version"], "destination_id": target["id"]},
    )
    assert carried["predecessor_id"] == first["id"] and carried["entry_kind"] == "carried"
    call(
        employee,
        "PATCH",
        f"/work-items/{item['id']}",
        json={"version": item["version"], "title": "Renamed later"},
    )
    assert call(employee, "GET", path + "/worksheet")["tickets"][0]["title"] == "Operations ticket"
    old = call(manager, "GET", path + "/snapshots")[0]
    revised = call(
        manager,
        "POST",
        path + "/snapshot-corrections",
        201,
        json={
            "snapshot_id": old["id"],
            "reason": "Review approved effort",
            "completed_count": 0,
            "remaining_minutes": 60,
            "logged_minutes": 26,
            "capacity_minutes": old["capacity_minutes"],
        },
    )
    assert revised["revision"] == old["revision"] + 1
    assert call(manager, "GET", path + "/worksheet")["summary"]["logged_minutes"] == 26
    assert call(employee, "GET", path + "/worksheet")["summary"]["logged_minutes"] == 25
    assert any(v["id"] == old["id"] for v in call(manager, "GET", path + "/snapshots"))

    retro_path = source_path + "/retrospective"
    retro = call(
        employee,
        "POST",
        retro_path + "/entries",
        201,
        json={"kind": "blocker", "text": "Slow handover"},
    )
    note = next(v for v in retro["entries"] if v.get("text") == "Slow handover")
    note_path = retro_path + f"/entries/{note['id']}"
    retro = call(
        employee,
        "PATCH",
        note_path,
        json={"version": retro["version"], "text": "Slow test handover"},
    )
    assert any(v.get("edited_at") for v in retro["entries"])
    action = call(
        manager,
        "POST",
        note_path + "/action",
        201,
        json={
            "title": "Improve handover",
            "due_date": tuesday,
            "owner_id": note["author_id"],
        },
    )
    assert action["retro_entry_key"] == note["id"]
    history = call(employee, "GET", project_path + "/retrospective-actions")
    assert any(v["id"] == action["id"] and v["owners"] for v in history)


def test_native_work_review_and_private_files():
    tag = uuid4().hex[:10]
    password = os.environ["ACF_NATIVE_TEST_PASSWORD"]
    now = datetime.now(UTC)
    today = now.date().isoformat()
    with (
        httpx.Client(base_url=API, timeout=30) as admin,
        httpx.Client(base_url=API, timeout=30) as manager,
        httpx.Client(base_url=API, timeout=30) as employee,
        httpx.Client(base_url=API, timeout=30) as outsider,
    ):
        login(admin, os.environ["ACF_NATIVE_TEST_EMAIL"], password)
        assert "ADMIN" in call(admin, "GET", "/me")["roles"]
        mid = invite(admin, manager, tag, "MANAGER", password)
        eid = invite(admin, employee, tag, "EMPLOYEE", password)
        outsider_id = invite(admin, outsider, tag + "x", "EMPLOYEE", password)
        unit = call(
            admin,
            "POST",
            "/org-units",
            201,
            json={
                "kind": "department",
                "code": tag,
                "name": "Verification department",
            },
        )
        for user_id in (mid, eid):
            call(
                admin,
                "POST",
                "/memberships/department",
                201,
                json={
                    "department_id": unit["id"],
                    "user_id": user_id,
                },
            )
        project = call(
            admin,
            "POST",
            "/projects",
            201,
            json={
                "name": "Verification project",
                "department_id": unit["id"],
                "manager_id": mid,
                "code": tag,
                "timezone": "UTC",
            },
        )
        project_path = f"/projects/{project['id']}"
        call(manager, "POST", project_path + "/memberships", 201, json={"user_id": eid})
        members = call(employee, "GET", project_path + "/memberships")
        assert {member["user_id"] for member in members} == {mid, eid}
        assert call(manager, "GET", "/handovers") == []
        assert call(outsider, "GET", "/projects") == []
        call(outsider, "GET", project_path + "/work-items", 404)
        call(outsider, "GET", project_path + "/memberships", 404)

        sprint = call(
            manager,
            "POST",
            project_path + "/sprints",
            201,
            json={
                "name": "Verification sprint",
                "start_date": today,
                "end_date": today,
            },
        )
        sprint_path = f"/sprints/{sprint['id']}"
        sprint = call(manager, "PATCH", sprint_path, json={"state": "active", "version": 1})
        item = call(
            employee, "POST", project_path + "/work-items", 201, json={"title": "Test item"}
        )
        item_path = f"/work-items/{item['id']}"
        assert call(employee, "GET", project_path + "/my-work-items") == []
        call(manager, "POST", item_path + "/assignments", 201, json={"user_id": eid})
        assert [row["id"] for row in call(employee, "GET", project_path + "/my-work-items")] == [
            item["id"]
        ]
        assert call(manager, "GET", project_path + "/my-work-items") == []
        call(outsider, "GET", project_path + "/my-work-items", 404)

        chat_path = project_path + "/chat"
        question = {"question": 'Find tickets called "Test item"'}
        call(outsider, "POST", chat_path, 404, json=question)
        rejected = employee.post(chat_path, json=question)
        assert rejected.status_code == 403
        chat = call(employee, "POST", chat_path, json=question)
        assert chat["sources"] == [
            {"id": item["id"], "kind": "ticket", "title": "Test item", "status": "open"}
        ]
        chat = call(employee, "POST", chat_path, json={"question": "How many tickets are mine?"})
        assert chat["answer"] == "1 matching ticket in this project."
        chat = call(manager, "POST", chat_path, json={"question": "What is the current sprint?"})
        assert chat["sources"][0]["id"] == sprint["id"]
        question = {"question": "Give me an overview of all projects"}
        chat = call(employee, "POST", "/chat", json=question)
        assert [source["id"] for source in chat["sources"]] == [project["id"]]
        assert "1 open tickets (0 blocked)" in chat["answer"]
        assert sprint["name"] in chat["answer"]
        assert call(employee, "POST", chat_path, json=question) == chat
        assert call(outsider, "POST", "/chat", json=question)["sources"] == []
        assert employee.post("/chat", json=question).status_code == 403

        call(employee, "POST", item_path + "/comments", 201, json={"body": "Verified."})
        call(
            manager,
            "POST",
            sprint_path + "/items",
            201,
            json={
                "item_id": item["id"],
                "initial_minutes": 60,
            },
        )
        update = {"title": "Test item", "status": "done", "version": item["version"]}
        call(employee, "PATCH", item_path, json=update)
        call(employee, "PATCH", item_path, 409, json=update)
        call(outsider, "GET", item_path, 404)
        entry = call(
            employee,
            "POST",
            "/work-entries",
            201,
            json={
                "kind": "worklog",
                "business_date": today,
                "project_id": project["id"],
                "sprint_id": sprint["id"],
                "item_id": item["id"],
                "minutes": 45,
            },
        )
        decision = f"/work-entries/{entry['id']}/decision"
        call(employee, "PATCH", decision, 403, json={"state": "approved", "version": 1})
        call(manager, "PATCH", decision, json={"state": "approved", "version": 1})
        evidence = call(employee, "GET", f"/evidence?project_id={project['id']}")
        assert evidence[0]["source_id"] == entry["id"]
        assert call(outsider, "GET", f"/evidence?employee_id={eid}") == []
        verify_ticket_management(
            manager, employee, outsider, project_path, sprint_path, outsider_id
        )
        call(manager, "PATCH", sprint_path, json={"state": "closed", "version": sprint["version"]})
        snapshot = call(employee, "GET", sprint_path + "/snapshots")[0]
        assert snapshot["completed_count"] == 1 and snapshot["logged_minutes"] == 45
        overview = call(employee, "GET", sprint_path + "/dashboard/overview")[0]
        assert overview["completed_count"] == 1 and overview["logged_minutes"] == 45
        call(outsider, "GET", sprint_path + "/dashboard/overview", 404)
        policy = call(manager, "GET", project_path + "/checkin-policy")
        assert policy["revision"] == 0
        policy = call(
            manager,
            "PUT",
            project_path + "/checkin-policy",
            json={
                "revision": 0,
                "enabled": True,
                "local_time": "00:00",
            },
        )
        assert policy["enabled"] and policy["revision"] == 1
        retro = call(
            manager,
            "POST",
            sprint_path + "/retrospective",
            201,
            json={
                "observations": ["Verification complete"],
                "actions": [{"title": "Follow-up"}],
            },
        )
        assert retro["work_items"][0]["kind"] == "action"
        verify_sprint_operations(manager, employee, project_path, sprint_path)

        template = call(
            admin,
            "POST",
            "/review-templates",
            201,
            json={
                "name": "Verification template",
                "questions": [{"code": "delivery", "prompt": "What shipped?", "scored": True}],
            },
        )
        cycle = call(
            admin,
            "POST",
            "/review-cycles",
            201,
            json={
                "kind": "monthly",
                "name": "Verification cycle",
                "period_start": today,
                "period_end": today,
                "deadline": (now + timedelta(days=2)).isoformat(),
                "template_id": template["id"],
                "employee_ids": [eid],
            },
        )
        review_id = next(
            record["id"]
            for record in call(employee, "GET", "/reviews")
            if record["cycle_id"] == cycle["id"]
        )
        review_path = f"/reviews/{review_id}"
        call(outsider, "GET", review_path, 404)
        monthly = {"question": f"Show my monthly reviews for {now:%B %Y}"}
        chat = call(employee, "POST", "/chat", json=monthly)
        assert [source["id"] for source in chat["sources"]] == [review_id]
        assert "self-review" in chat["answer"]
        quarter = (now.month - 1) // 3 + 1
        quarterly = {"question": f"Quarterly review overview for Q{quarter} {now.year}"}
        chat = call(manager, "POST", chat_path, json=quarterly)
        assert [source["id"] for source in chat["sources"]] == [review_id]
        assert f"monthly reviews for Q{quarter} {now.year}" in chat["answer"]
        assert call(outsider, "POST", "/chat", json=quarterly)["sources"] == []
        other_quarter = {"question": f"Show reviews for Q{quarter % 4 + 1} {now.year}"}
        assert call(employee, "POST", "/chat", json=other_quarter)["sources"] == []
        references = call(employee, "GET", review_path + "/evidence")
        source = next(reference for reference in references if reference["id"] == evidence[0]["id"])
        suggested = call(
            employee,
            "POST",
            review_path + "/draft-suggestion",
            json={"question_code": "delivery", "evidence_ids": [source["id"]]},
        )
        assert suggested["evidence"] == [source] and "[Evidence 1]" in suggested["text"]
        call(outsider, "GET", review_path + f"/evidence/{source['id']}", 404)
        self_submission = call(
            employee,
            "POST",
            review_path + "/self",
            201,
            json={
                "answers": {"delivery": "Shipped the test item."},
                "evidence_ids": {"delivery": [evidence[0]["id"]]},
            },
        )
        feedback = call(manager, "GET", review_path)["submissions"][0]
        call(
            manager,
            "PUT",
            review_path + f"/feedback/{feedback['id']}",
            json={"answers": {"delivery": "Verified completion."}},
        )
        formal = {"answers": {"delivery": "Verified work."}, "scores": {"delivery": 4}}
        call(manager, "POST", review_path + "/formal", 403, json=formal)
        formal_submission = call(admin, "POST", review_path + "/formal", 201, json=formal)

        s3 = os.getenv("ACF_NATIVE_TEST_S3") == "true"
        if s3:
            source = io.BytesIO()
            Image.new("RGB", (12, 12), "white").save(source, format="PNG")
            attachment = call(
                employee,
                "POST",
                review_path + f"/submissions/{self_submission['id']}/attachments",
                201,
                content=source.getvalue(),
                headers={"Content-Type": "image/png"},
            )
            download = f"/review-files/{attachment['id']}/download"
            assert call(employee, "GET", download).content.startswith(b"\x89PNG")
            call(outsider, "GET", download, 404)
            ticket_files = item_path + "/attachments"
            ticket_file = call(
                employee,
                "POST",
                ticket_files,
                201,
                content=source.getvalue(),
                headers={"Content-Type": "image/png"},
            )
            assert call(manager, "GET", ticket_files)[0]["id"] == ticket_file["id"]
            ticket_download = f"{ticket_files}/{ticket_file['id']}/download"
            assert call(manager, "GET", ticket_download).content.startswith(b"\x89PNG")
            call(outsider, "GET", ticket_download, 404)
            call(employee, "GET", f"/review-files/{ticket_file['id']}/download", 404)
            document = call(
                employee,
                "POST",
                ticket_files + "?filename=notes.txt",
                201,
                content=b"Planning notes",
                headers={"Content-Type": "text/plain"},
            )
            assert document["filename"] == "notes.txt"
            result = call(employee, "GET", f"{ticket_files}/{document['id']}/download")
            assert result.content == b"Planning notes"
            assert result.headers["content-type"] == "application/octet-stream"

        publication = call(
            admin,
            "POST",
            review_path + "/publications",
            201,
            json={
                "version": call(admin, "GET", review_path)["version"],
                "formal_submission_id": formal_submission["id"],
                "rationale": "Verification result",
            },
        )
        assert publication["publication"]["scores"]["weighted_score"] == 4
        assert publication["publication"]["answers"]["evidence"][0]["id"] == evidence[0]["id"]
        call(
            employee,
            "POST",
            review_path + "/acknowledgments",
            201,
            json={"publication_id": publication["publication"]["id"]},
        )
        if s3:
            export = call(
                employee,
                "POST",
                review_path + f"/publications/{publication['publication']['id']}/exports",
                201,
                json={"format": "pdf"},
            )
            assert call(
                employee, "GET", f"/review-files/{export['id']}/download"
            ).content.startswith(b"%PDF")

        formal["scores"]["delivery"] = 5
        corrected_formal = call(admin, "POST", review_path + "/formal", 201, json=formal)
        call(
            admin,
            "POST",
            review_path + "/publications",
            201,
            json={
                "version": call(admin, "GET", review_path)["version"],
                "formal_submission_id": corrected_formal["id"],
                "rationale": "Correction test",
            },
        )
        history = call(employee, "GET", review_path)["submissions"]
        assert [r["scores"]["weighted_score"] for r in history if r["kind"] == "publication"] == [
            4,
            5,
        ]

        webhook_secret = os.getenv("ACF_NATIVE_TEST_WEBHOOK_SECRET")
        if webhook_secret:
            verify_webhook(admin, manager, project, now, webhook_secret)


def wait_for(load, select):
    deadline = monotonic() + 25
    while monotonic() < deadline:
        value = select(load())
        if value is not None:
            return value
        sleep(0.25)
    pytest.fail("The worker did not apply the expected job")


def verify_webhook(admin, manager, project, now, secret):
    repo_id = uuid4().int % (2**62)
    connection = call(
        admin,
        "POST",
        "/integrations/github/connections",
        201,
        json={
            "project_id": project["id"],
            "repository_id": repo_id,
            "full_name": "example/verification",
        },
    )
    base = f"/integrations/github/connections/{connection['id']}"
    work_path = f"/projects/{project['id']}/work-items"
    issue_id = uuid4().int % (2**62)

    def deliver(action, title, updated_at, delivery_id, expected=202, *, comment=None):
        raw = json.dumps(
            {
                "action": action,
                "repository": {"id": repo_id},
                "issue": {
                    "id": issue_id,
                    "number": 1,
                    "title": title,
                    "body": None,
                    "state": "open",
                    "updated_at": updated_at.isoformat(),
                },
                **({"comment": comment} if comment is not None else {}),
            }
        ).encode()
        signature = hmac.digest(secret.encode(), raw, "sha256").hex()
        return call(
            admin,
            "POST",
            base + "/webhook",
            expected,
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Delivery": delivery_id,
                "X-GitHub-Event": "issues" if comment is None else "issue_comment",
                "X-Hub-Signature-256": f"sha256={signature}",
            },
        )

    initial_delivery_id = uuid4().hex
    assert deliver("opened", "Provider issue", now, initial_delivery_id)["status"] == "accepted"
    assert deliver("opened", "Provider issue", now, initial_delivery_id)["status"] == "duplicate"
    item = wait_for(
        lambda: call(manager, "GET", work_path),
        lambda items: next((item for item in items if item["title"] == "Provider issue"), None),
    )
    item_path = f"/work-items/{item['id']}"
    call(
        manager,
        "PATCH",
        item_path,
        json={"version": item["version"], "title": "Local edit", "status": "open"},
    )
    deliver("edited", "Provider edit", now + timedelta(seconds=1), uuid4().hex)
    conflict = wait_for(
        lambda: call(admin, "GET", base + "/conflicts"),
        lambda conflicts: next(
            (record for record in conflicts if record["state"] == "awaiting_resolution"), None
        ),
    )
    assert call(manager, "GET", item_path)["title"] == "Local edit"
    call(
        admin,
        "POST",
        base + f"/conflicts/{conflict['id']}/resolve",
        json={
            "version": conflict["version"],
            "choice": "use_provider",
            "reason": "Synthetic verified delivery",
        },
    )
    assert call(manager, "GET", item_path)["title"] == "Provider edit"

    comment = {
        "id": issue_id,
        "user": {"id": 42, "login": "reviewer"},
        "body": "Provider comment",
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }
    delivery_id = uuid4().hex
    assert (
        deliver("created", "Provider edit", now, delivery_id, comment=comment)["status"]
        == "accepted"
    )
    assert (
        deliver("created", "Provider edit", now, delivery_id, comment=comment)["status"]
        == "duplicate"
    )
    imported = wait_for(
        lambda: call(manager, "GET", item_path)["comments"],
        lambda comments: next(
            (value for value in comments if value["body"] == comment["body"]), None
        ),
    )
    assert imported["author_name"] == "reviewer"
    comment = {
        **comment,
        "body": "Edited comment",
        "updated_at": (now + timedelta(seconds=2)).isoformat(),
    }
    deliver("edited", "Provider edit", now, uuid4().hex, comment=comment)
    edited = wait_for(
        lambda: call(manager, "GET", item_path)["comments"],
        lambda comments: next(
            (value for value in comments if value["body"] == comment["body"]), None
        ),
    )
    assert edited["id"] == imported["id"]
    deliver("deleted", "Provider edit", now, uuid4().hex, comment=comment)
    wait_for(
        lambda: call(manager, "GET", item_path)["comments"],
        lambda comments: True if all(value["id"] != imported["id"] for value in comments) else None,
    )
