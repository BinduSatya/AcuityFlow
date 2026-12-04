from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_manual_sprint_baseline_and_close(tmp_path):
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
                "name": "Operations closeout",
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
            json={"project_id": "proj-manual", "title": "Finish demo"},
        )
        assert ticket.status_code == 201, ticket.text
        ticket_id = ticket.json()["id"]
        added = http.post(
            f"/api/v1/sprints/{sprint_id}/tickets",
            headers=headers,
            json={"ticket_id": ticket_id, "estimate_minutes": 120},
        )
        assert added.status_code == 201, added.text
        assert http.post(f"/api/v1/sprints/{sprint_id}/start", headers=headers).status_code == 200
        baseline = http.get(f"/api/v1/sprints/{sprint_id}/snapshots").json()
        assert next(row for row in baseline if row["unit"] == "HOURS")["baseline"] == 120
        assert (
            http.post(f"/api/v1/sprints/{sprint_id}/close", headers=headers, json={}).status_code
            == 422
        )
        closed = http.post(
            f"/api/v1/sprints/{sprint_id}/close",
            headers=headers,
            json={"exception_reason": "Carry to next sprint"},
        )
        assert closed.status_code == 200, closed.text
        assert closed.json()["unresolvedTicketIds"] == [ticket_id]
        assert (
            http.patch(
                f"/api/v1/tickets/{ticket_id}",
                headers=headers,
                json={"version": 1, "status": "DONE"},
            ).status_code
            == 409
        )
        assert len(http.get(f"/api/v1/sprints/{sprint_id}/snapshots").json()) == 4
