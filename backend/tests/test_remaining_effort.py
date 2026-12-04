from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_assignee_updates_explicit_remaining_effort_and_closed_sprint_freezes_it(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        sprint = http.post(
            "/api/v1/sprints",
            headers=headers,
            json={
                "project_id": "proj-manual",
                "name": "Effort update",
                "start_date": "2026-11-30",
                "end_date": "2026-12-02",
                "release_date": "2026-12-02",
            },
        )
        assert sprint.status_code == 201, sprint.text
        sprint_id = sprint.json()["id"]
        ticket = http.post(
            "/api/v1/tickets",
            headers=headers,
            json={"project_id": "proj-manual", "title": "Explicit remaining effort"},
        )
        assert ticket.status_code == 201, ticket.text
        ticket_id = ticket.json()["id"]
        assert (
            http.put(
                f"/api/v1/tickets/{ticket_id}/assignees",
                headers=headers,
                json={"version": 1, "employee_ids": ["emp-c1"]},
            ).status_code
            == 200
        )
        assert (
            http.post(
                f"/api/v1/sprints/{sprint_id}/tickets",
                headers=headers,
                json={"ticket_id": ticket_id, "estimate_minutes": 120},
            ).status_code
            == 201
        )
        assert http.post(f"/api/v1/sprints/{sprint_id}/start", headers=headers).status_code == 200
        headers = authenticate(http, "mira@example.test")
        rows = http.get(f"/api/v1/sprints/{sprint_id}/tickets", headers=headers)
        assert rows.status_code == 200, rows.text
        assert rows.json()[0]["remainingMinutes"] == 120
        url = f"/api/v1/sprints/{sprint_id}/tickets/{ticket_id}/remaining"
        updated = http.put(url, headers=headers, json={"version": 1, "remaining_minutes": 75})
        assert updated.status_code == 200, updated.text
        assert updated.json()["remaining_version"] == 2
        assert (
            http.get(f"/api/v1/sprints/{sprint_id}", headers=headers).json()["facts"][
                "remainingMinutes"
            ]
            == 75
        )
        assert (
            http.put(url, headers=headers, json={"version": 1, "remaining_minutes": 60}).status_code
            == 409
        )
        headers = authenticate(http)
        assert (
            http.post(
                f"/api/v1/sprints/{sprint_id}/close",
                headers=headers,
                json={"exception_reason": "Carried forward"},
            ).status_code
            == 200
        )
        assert (
            http.put(url, headers=headers, json={"version": 2, "remaining_minutes": 60}).status_code
            == 409
        )
