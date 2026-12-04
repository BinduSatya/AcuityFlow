import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def client_for_seed(tmp_path, data):
    seed = tmp_path / "access-seed.json"
    seed.write_text(json.dumps(data), encoding="utf-8")
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=seed,
        runtime_file=tmp_path / "state.json",
    )
    return TestClient(create_app(settings))


@pytest.fixture
def test_client(tmp_path):
    data = json.loads(SEED.read_text(encoding="utf-8"))
    with client_for_seed(tmp_path, data) as http:
        yield http


def test_future_project_grant_does_not_enable_project_access(tmp_path):
    data = json.loads(SEED.read_text(encoding="utf-8"))
    grant = next(
        row
        for row in data["tables"]["project_memberships"]
        if row["employee_id"] == "emp-m2" and row["project_id"] == "proj-manual"
    )
    grant["valid_from"] = "2099-01-01T00:00:00+00:00"
    with client_for_seed(tmp_path, data) as http:
        authenticate(http, "daniel@example.test")
        assert "proj-manual" not in {row["id"] for row in http.get("/api/v1/projects").json()}
        assert http.get("/api/v1/projects/proj-manual").status_code == 404


def test_shared_project_does_not_grant_leave_approval(tmp_path):
    data = json.loads(SEED.read_text(encoding="utf-8"))
    data["tables"]["manager_assignments"] = [
        row
        for row in data["tables"]["manager_assignments"]
        if not (row["employee_id"] == "emp-c1" and row["manager_employee_id"] == "emp-m2")
    ]
    with client_for_seed(tmp_path, data) as http:
        headers = authenticate(http, "mira@example.test")
        created = http.post(
            "/api/v1/leaves",
            headers=headers,
            json={"start_date": "2026-12-20", "end_date": "2026-12-20"},
        )
        assert created.status_code == 201, created.text
        leave_id = created.json()["id"]
        headers = authenticate(http, "daniel@example.test")
        assert leave_id not in {row["id"] for row in http.get("/api/v1/leaves").json()}
        assert (
            http.post(
                f"/api/v1/leaves/{leave_id}/decision",
                headers=headers,
                json={"decision": "APPROVED", "version": 1},
            ).status_code
            == 404
        )
        authenticate(http, "priya@example.test")
        assert next(row for row in http.get("/api/v1/leaves").json() if row["id"] == leave_id)[
            "canDecide"
        ]


def test_contributor_can_edit_own_ticket_but_cannot_choose_severity(test_client):
    http = test_client
    headers = authenticate(http, "mira@example.test")
    denied = http.post(
        "/api/v1/tickets",
        headers=headers,
        json={"project_id": "proj-manual", "title": "Own work", "severity": "CRITICAL"},
    )
    assert denied.status_code == 404
    created = http.post(
        "/api/v1/tickets",
        headers=headers,
        json={"project_id": "proj-manual", "title": "Own work"},
    )
    assert created.status_code == 201, created.text
    ticket = created.json()
    updated = http.patch(
        f"/api/v1/tickets/{ticket['id']}",
        headers=headers,
        json={"version": ticket["version"], "status": "IN_PROGRESS"},
    )
    assert updated.status_code == 200, updated.text
    headers = authenticate(http, "priya@example.test")
    assert (
        http.post(
            "/api/v1/tickets",
            headers=headers,
            json={"project_id": "proj-manual", "title": "Out of scope", "severity": "HIGH"},
        ).status_code
        == 404
    )


def test_closed_connected_sprint_ticket_rejects_update(test_client):
    http = test_client
    headers = authenticate(http, "priya@example.test")
    ticket = http.get("/api/v1/tickets/t-130").json()
    assert (
        http.patch(
            "/api/v1/tickets/t-130",
            headers=headers,
            json={"version": ticket["version"], "title": "Changed after closure"},
        ).status_code
        == 409
    )
