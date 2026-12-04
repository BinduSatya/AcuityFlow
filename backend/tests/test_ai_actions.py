from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_confirmed_assistant_action_revalidates_scope_and_version(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        ticket = http.post(
            "/api/v1/tickets",
            headers=headers,
            json={"project_id": "proj-manual", "title": "Human confirmed task"},
        ).json()
        ticket_id = ticket["id"]
        assigned = http.put(
            f"/api/v1/tickets/{ticket_id}/assignees",
            headers=headers,
            json={"version": 1, "employee_ids": ["emp-c1"]},
        )
        assert assigned.status_code == 200, assigned.text
        headers = authenticate(http, "mira@example.test")
        proposed = http.post(
            "/api/v1/ai/actions/proposals",
            headers=headers,
            json={"ticket_id": ticket_id, "version": 2, "status": "DONE"},
        )
        assert proposed.status_code == 201, proposed.text
        proposal_id = proposed.json()["id"]
        assert proposed.json()["provider"] == "MANUAL"
        assert proposed.json()["citations"] == [{"type": "ticket", "id": ticket_id}]
        assert http.get(f"/api/v1/tickets/{ticket_id}").json()["status"] == "TODO"
        headers = authenticate(http, "admin@example.test")
        assert (
            http.post(
                f"/api/v1/ai/actions/proposals/{proposal_id}/confirm", headers=headers
            ).status_code
            == 404
        )
        headers = authenticate(http, "mira@example.test")
        confirmed = http.post(
            f"/api/v1/ai/actions/proposals/{proposal_id}/confirm", headers=headers
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["ticket"]["status"] == "DONE"
        assert confirmed.json()["ticket"]["version"] == 3
        assert (
            http.post(
                f"/api/v1/ai/actions/proposals/{proposal_id}/confirm", headers=headers
            ).status_code
            == 200
        )
        assert any(row["ticket_id"] == ticket_id for row in http.get("/api/v1/evidence").json())


def test_stale_or_dismissed_proposal_cannot_execute(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        ticket = http.post(
            "/api/v1/tickets",
            headers=headers,
            json={"project_id": "proj-manual", "title": "Stale task"},
        ).json()
        ticket_id = ticket["id"]
        proposed = http.post(
            "/api/v1/ai/actions/proposals",
            headers=headers,
            json={"ticket_id": ticket_id, "version": 1, "status": "IN_PROGRESS"},
        )
        assert proposed.status_code == 201, proposed.text
        proposal_id = proposed.json()["id"]
        changed = http.patch(
            f"/api/v1/tickets/{ticket_id}", headers=headers, json={"version": 1, "status": "HOLD"}
        )
        assert changed.status_code == 200, changed.text
        assert (
            http.post(
                f"/api/v1/ai/actions/proposals/{proposal_id}/confirm", headers=headers
            ).status_code
            == 409
        )
        assert http.get(f"/api/v1/tickets/{ticket_id}").json()["status"] == "HOLD"
        dismissed = http.post(
            f"/api/v1/ai/actions/proposals/{proposal_id}/dismiss", headers=headers
        )
        assert dismissed.status_code == 200, dismissed.text
        assert (
            http.post(
                f"/api/v1/ai/actions/proposals/{proposal_id}/confirm", headers=headers
            ).status_code
            == 409
        )
        assert (
            http.post(
                "/api/v1/ai/actions/proposals",
                headers=headers,
                json={"ticket_id": "t-142", "version": 1, "status": "DONE"},
            ).status_code
            == 409
        )
