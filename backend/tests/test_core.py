import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import JsonStore, validate

SEED = Path(__file__).resolve().parents[1] / "data/seed/acuityflow.json"


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client, settings


def authenticate(client, email="admin@example.test"):
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "synthetic-password-123"}
    )
    assert response.status_code == 200, response.text
    return {"x-csrf-token": client.cookies["af_csrf"]}


def test_seed_copy_and_restart(client):
    http, config = client
    before = SEED.read_bytes()
    headers = authenticate(http)
    created = http.post(
        "/api/v1/tickets",
        headers=headers,
        json={"project_id": "proj-manual", "title": "Persistent manual task"},
    )
    assert created.status_code == 201, created.text
    ticket_id = created.json()["id"]
    assert http.get(f"/api/v1/tickets/{ticket_id}").status_code == 200
    restarted = JsonStore(SEED, config.runtime_file, config.demo_password)
    assert any(t["id"] == ticket_id for t in restarted.snapshot()["tables"]["tickets"])
    assert SEED.read_bytes() == before


def test_auth_scope_and_conflict(client):
    http, _ = client
    assert http.get("/api/v1/projects").status_code == 401
    headers = authenticate(http, "mira@example.test")
    assert (
        http.patch("/api/v1/tickets/t-156", json={"version": 1, "title": "Wrong"}).status_code
        == 403
    )
    pending = http.patch(
        "/api/v1/tickets/t-156",
        headers=headers,
        json={"version": 1, "title": "Revised notification service"},
    )
    assert pending.status_code == 200, pending.text
    assert pending.json()["status"] == "PENDING_SIMULATED_SYNC"
    assert http.get("/api/v1/tickets/t-156").json()["title"] != "Revised notification service"
    headers = authenticate(http, "priya@example.test")
    sync = http.post("/api/v1/integrations/conn-gh/sync", headers=headers)
    assert sync.status_code == 200, sync.text
    assert pending.json()["commandId"] in sync.json()["applied"]
    assert http.get("/api/v1/tickets/t-156").json()["title"] == "Revised notification service"
    assert (
        http.patch(
            "/api/v1/tickets/t-156", headers=headers, json={"version": 1, "severity": "LOW"}
        ).status_code
        == 422
    )
    assert http.get("/api/v1/tickets/absent").status_code == 404
    assert all(p["id"] in {"proj-gh", "proj-manual"} for p in http.get("/api/v1/projects").json())


def test_project_refresh_uses_member_scope_and_leaves_writes_queued(client):
    http, _ = client
    headers = authenticate(http, "mira@example.test")
    pending = http.patch(
        "/api/v1/tickets/t-156",
        headers=headers,
        json={"version": 1, "title": "Outbound change"},
    )
    assert pending.status_code == 200, pending.text
    with http.app.state.store.transaction() as tables:
        fixture = next(
            row
            for row in tables["provider_simulated_records"]
            if row["external_id"] == "gh-issue-156"
        )
        fixture["payload"]["title"] = "Inbound provider change"
        fixture["payload"]["version"] += 1
    result = http.post("/api/v1/projects/proj-gh/sync", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["updated"] >= 1
    assert http.get("/api/v1/tickets/t-156").json()["title"] == "Inbound provider change"
    state = http.app.state.store.snapshot()["tables"]
    assert any(
        row["id"] == pending.json()["commandId"] and row["status"] == "PENDING"
        for row in state["outbox"]
    )
    assert http.post("/api/v1/projects/proj-gh/sync", headers=headers).json()["updated"] == 0
    assert http.post("/api/v1/integrations/conn-gh/sync", headers=headers).status_code == 404
    headers = authenticate(http, "daniel@example.test")
    assert http.post("/api/v1/projects/proj-gh/sync", headers=headers).status_code == 404


def test_invalid_reference_rolls_back(client):
    _, config = client
    db = JsonStore(SEED, config.runtime_file, config.demo_password)
    original = db.snapshot()
    with pytest.raises(ValueError), db.transaction() as tables:
        tables["project_tickets"].append(
            {"id": "broken", "ticket_id": "missing", "project_id": "proj-gh"}
        )
    assert db.snapshot() == original


def test_duplicate_id_rejected():
    data = json.loads(SEED.read_text(encoding="utf-8"))
    data["tables"]["users"].append(data["tables"]["users"][0].copy())
    with pytest.raises(ValueError, match="duplicate"):
        validate(data)


def test_cross_organisation_comment_reference_rejected():
    data = json.loads(SEED.read_text(encoding="utf-8"))
    second = data["tables"]["organisations"][0].copy()
    second["id"] = "org-other"
    data["tables"]["organisations"].append(second)
    data["tables"]["ticket_comments"][0]["organisation_id"] = "org-other"
    with pytest.raises(ValueError, match="cross-organisation"):
        validate(data)


def test_leave_approval_and_overlap(client):
    http, _ = client
    headers = authenticate(http, "leo@example.test")
    payload = {"start_date": "2026-12-15", "end_date": "2026-12-15", "partial_minutes": 240}
    created = http.post("/api/v1/leaves", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    assert http.post("/api/v1/leaves", headers=headers, json=payload).status_code == 409
    leave_id = created.json()["id"]
    assert (
        http.post(
            f"/api/v1/leaves/{leave_id}/decision",
            headers=headers,
            json={"decision": "APPROVED", "version": 1},
        ).status_code
        == 403
    )
    headers = authenticate(http, "admin@example.test")
    approved = http.post(
        f"/api/v1/leaves/{leave_id}/decision",
        headers=headers,
        json={"decision": "APPROVED", "version": 1},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    assert (
        http.post(
            f"/api/v1/leaves/{leave_id}/decision",
            headers=headers,
            json={"decision": "APPROVED", "version": 1},
        ).status_code
        == 409
    )


def test_manual_ticket_worklog_and_version(client):
    http, _ = client
    headers = authenticate(http)
    created = http.post(
        "/api/v1/tickets",
        headers=headers,
        json={"project_id": "proj-manual", "title": "Backend integration"},
    )
    assert created.status_code == 201, created.text
    ticket_id = created.json()["id"]
    updated = http.patch(
        f"/api/v1/tickets/{ticket_id}",
        headers=headers,
        json={"version": 1, "status": "IN_PROGRESS"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert (
        http.patch(
            f"/api/v1/tickets/{ticket_id}", headers=headers, json={"version": 1, "status": "DONE"}
        ).status_code
        == 409
    )
    logged = http.post(
        "/api/v1/worklogs",
        headers=headers,
        json={"ticket_id": ticket_id, "work_date": "2026-12-03", "minutes": 90},
    )
    assert logged.status_code == 201, logged.text
    assert any(
        w["id"] == logged.json()["id"]
        for w in http.get(f"/api/v1/worklogs?ticket_id={ticket_id}").json()
    )


def test_contributor_can_record_only_own_work(client):
    http, _ = client
    headers = authenticate(http, "mira@example.test")
    employee_id = http.get("/api/v1/me").json()["employeeId"]
    ticket_request = {"project_id": "proj-manual", "title": "My own work"}
    forged_ticket = http.post(
        "/api/v1/tickets", headers=headers, json={**ticket_request, "employee_id": "emp-m2"}
    )
    assert forged_ticket.status_code == 422
    created = http.post("/api/v1/tickets", headers=headers, json=ticket_request)
    assert created.status_code == 201, created.text
    ticket = created.json()
    assert ticket["assigneeIds"] == [employee_id]
    log = {"ticket_id": ticket["id"], "work_date": "2026-12-03", "minutes": 30}
    assert (
        http.post(
            "/api/v1/worklogs", headers=headers, json={**log, "employee_id": "emp-m2"}
        ).status_code
        == 422
    )
    recorded = http.post("/api/v1/worklogs", headers=headers, json=log)
    assert recorded.status_code == 201, recorded.text
    assert recorded.json()["employee_id"] == employee_id
    assert (
        http.put(
            f"/api/v1/tickets/{ticket['id']}/assignees",
            headers=headers,
            json={"version": ticket["version"], "employee_ids": ["emp-m2"]},
        ).status_code
        == 404
    )


def test_logout_revokes_session(client):
    http, _ = client
    headers = authenticate(http)
    assert http.get("/api/v1/me").status_code == 200
    assert http.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert http.get("/api/v1/me").status_code == 401


def test_approved_partial_leave_recalculates_capacity(client):
    http, _ = client
    headers = authenticate(http, "sam@example.test")
    before = http.get("/api/v1/sprints/sprint-04/capacity").json()
    assert len(before) == 1
    created = http.post(
        "/api/v1/leaves",
        headers=headers,
        json={"start_date": "2026-12-08", "end_date": "2026-12-08", "partial_minutes": 240},
    )
    assert created.status_code == 201, created.text
    assert (
        http.get("/api/v1/sprints/sprint-04/capacity").json()[0]["availableMinutes"]
        == before[0]["availableMinutes"]
    )
    headers = authenticate(http, "admin@example.test")
    approved = http.post(
        f"/api/v1/leaves/{created.json()['id']}/decision",
        headers=headers,
        json={"decision": "APPROVED", "version": 1},
    )
    assert approved.status_code == 200, approved.text
    after = next(
        row
        for row in http.get("/api/v1/sprints/sprint-04/capacity").json()
        if row["employeeId"] == "emp-c3"
    )
    assert after["approvedLeaveMinutes"] == before[0]["approvedLeaveMinutes"] + 240
    assert after["availableMinutes"] < before[0]["availableMinutes"]


def test_login_rate_limit(client):
    http, _ = client
    for _ in range(5):
        assert (
            http.post(
                "/api/v1/auth/login", json={"email": "admin@example.test", "password": "wrong"}
            ).status_code
            == 401
        )
    blocked = http.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.test", "password": "synthetic-password-123"},
    )
    assert blocked.status_code == 429


def test_organisation_switch_keeps_project_scope(client):
    http, _ = client
    with http.app.state.store.transaction() as tables:
        organisation = tables["organisations"][0].copy()
        organisation.update({"id": "org-second", "name": "Second demo organisation"})
        tables["organisations"].append(organisation)
        employee = next(row for row in tables["employees"] if row["id"] == "emp-admin").copy()
        employee.update({"id": "emp-admin-second", "organisation_id": "org-second"})
        tables["employees"].append(employee)
        membership = next(row for row in tables["memberships"] if row["id"] == "mem-admin").copy()
        membership.update(
            {
                "id": "mem-admin-second",
                "organisation_id": "org-second",
                "employee_id": employee["id"],
                "role": "CONTRIBUTOR",
            }
        )
        tables["memberships"].append(membership)
    headers = authenticate(http)
    switched = http.post(
        "/api/v1/auth/switch-organisation", headers=headers, json={"organisation_id": "org-second"}
    )
    assert switched.status_code == 200, switched.text
    assert switched.json()["role"] == "CONTRIBUTOR"
    assert http.get("/api/v1/projects").json() == []
    assert http.get("/api/v1/projects/proj-gh").status_code == 404
    headers = {"x-csrf-token": http.cookies["af_csrf"]}
    back = http.post(
        "/api/v1/auth/switch-organisation", headers=headers, json={"organisation_id": "org-demo"}
    )
    assert back.status_code == 200
    assert back.json()["role"] == "ADMIN"
