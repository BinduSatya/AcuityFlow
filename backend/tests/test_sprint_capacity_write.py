from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_manager_sets_versioned_sprint_capacity(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "daniel@example.test")
        sprint = http.post(
            "/api/v1/sprints",
            headers=headers,
            json={
                "project_id": "proj-manual",
                "name": "Capacity sprint",
                "start_date": "2026-12-07",
                "end_date": "2026-12-11",
                "release_date": "2026-12-11",
            },
        )
        assert sprint.status_code == 201, sprint.text
        sprint_id = sprint.json()["id"]
        url = f"/api/v1/sprints/{sprint_id}/capacity"
        created = http.put(
            url, headers=headers, json={"employee_id": "emp-c1", "bandwidth_pct": 50}
        )
        assert created.status_code == 200, created.text
        assert created.json()["availableMinutes"] == 1200
        assert created.json()["version"] == 1
        assert (
            http.put(
                url, headers=headers, json={"employee_id": "emp-c1", "bandwidth_pct": 60}
            ).status_code
            == 409
        )
        revised = http.put(
            url, headers=headers, json={"employee_id": "emp-c1", "bandwidth_pct": 60, "version": 1}
        )
        assert revised.status_code == 200, revised.text
        assert revised.json()["availableMinutes"] == 1440
        assert revised.json()["version"] == 2
        assert (
            http.put(
                url, headers=headers, json={"employee_id": "emp-c2", "bandwidth_pct": 100}
            ).status_code
            == 404
        )
        headers = authenticate(http, "mira@example.test")
        assert (
            http.put(
                url,
                headers=headers,
                json={"employee_id": "emp-c1", "bandwidth_pct": 100, "version": 2},
            ).status_code
            == 404
        )
        own = http.get(f"/api/v1/sprints/{sprint_id}/capacity")
        assert own.status_code == 200
        assert own.json()[0]["availableMinutes"] == 1440
