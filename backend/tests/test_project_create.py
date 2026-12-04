from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import JsonStore
from tests.test_core import SEED, authenticate


def project_payload(**changes):
    return {
        "name": "Team service",
        "timezone": "Asia/Kolkata",
        "calendar_id": "cal-1",
        "manager_ids": ["emp-m1", "emp-m2"],
        "member_ids": ["emp-c1", "emp-c4"],
        "primary_manager_id": "emp-m1",
        "worklog_required": True,
        **changes,
    }


def test_admin_creates_manual_project_with_scoped_grants(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        assert http.get("/api/v1/work-calendars").json()[0]["id"] == "cal-1"
        created = http.post("/api/v1/projects", headers=headers, json=project_payload())
        assert created.status_code == 201, created.text
        project_id = created.json()["id"]
        assert created.json()["provider_type"] == "manual"
        assert (
            http.post("/api/v1/projects", headers=headers, json=project_payload()).status_code
            == 409
        )
        persisted = JsonStore(SEED, settings.runtime_file, settings.demo_password).snapshot()[
            "tables"
        ]
        policy = next(
            row for row in persisted["project_policy_versions"] if row["project_id"] == project_id
        )
        assert policy["calendar_id"] == "cal-1"
        grants = [
            row for row in persisted["project_memberships"] if row["project_id"] == project_id
        ]
        assert len(grants) == 4
        assert sum(row["primary_manager"] for row in grants) == 1
        headers = authenticate(http, "mira@example.test")
        assert any(row["id"] == project_id for row in http.get("/api/v1/projects").json())
        ticket = http.post(
            "/api/v1/tickets",
            headers=headers,
            json={"project_id": project_id, "title": "First task"},
        )
        assert ticket.status_code == 201, ticket.text
        headers = authenticate(http, "leo@example.test")
        assert all(row["id"] != project_id for row in http.get("/api/v1/projects").json())
        assert http.get(f"/api/v1/projects/{project_id}").status_code == 404
        headers = authenticate(http, "priya@example.test")
        sprint = http.post(
            "/api/v1/sprints",
            headers=headers,
            json={
                "project_id": project_id,
                "name": "Team sprint",
                "start_date": "2026-12-07",
                "end_date": "2026-12-11",
                "release_date": "2026-12-11",
            },
        )
        assert sprint.status_code == 201, sprint.text


def test_project_create_rejects_invalid_grants_and_non_admin(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "priya@example.test")
        assert (
            http.post("/api/v1/projects", headers=headers, json=project_payload()).status_code
            == 403
        )
        headers = authenticate(http)
        assert (
            http.post(
                "/api/v1/projects", headers=headers, json=project_payload(manager_ids=["emp-c1"])
            ).status_code
            == 422
        )
        assert (
            http.post(
                "/api/v1/projects",
                headers=headers,
                json=project_payload(primary_manager_id="emp-c2"),
            ).status_code
            == 422
        )
        assert (
            http.post(
                "/api/v1/projects", headers=headers, json=project_payload(member_ids=["emp-m1"])
            ).status_code
            == 422
        )
