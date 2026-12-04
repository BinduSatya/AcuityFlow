from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_pending_leave_cancels_without_approval(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "leo@example.test")
        created = http.post(
            "/api/v1/leaves",
            headers=headers,
            json={"start_date": "2026-12-15", "end_date": "2026-12-15"},
        )
        assert created.status_code == 201, created.text
        leave_id = created.json()["id"]
        cancelled = http.post(
            f"/api/v1/leaves/{leave_id}/cancel", headers=headers, json={"version": 1}
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "CANCELLED"
        assert (
            http.post(
                f"/api/v1/leaves/{leave_id}/cancel", headers=headers, json={"version": 1}
            ).status_code
            == 409
        )
        assert (
            http.post(
                "/api/v1/leaves",
                headers=headers,
                json={"start_date": "2026-12-15", "end_date": "2026-12-15"},
            ).status_code
            == 201
        )


def test_approved_leave_stays_in_capacity_until_cancellation_approved(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "sam@example.test")
        before = http.get("/api/v1/sprints/sprint-04/capacity").json()[0]["availableMinutes"]
        created = http.post(
            "/api/v1/leaves",
            headers=headers,
            json={"start_date": "2026-12-08", "end_date": "2026-12-08", "partial_minutes": 240},
        )
        assert created.status_code == 201, created.text
        leave_id = created.json()["id"]
        headers = authenticate(http)
        approved = http.post(
            f"/api/v1/leaves/{leave_id}/decision",
            headers=headers,
            json={"decision": "APPROVED", "version": 1},
        )
        assert approved.status_code == 200, approved.text
        headers = authenticate(http, "sam@example.test")
        reduced = http.get("/api/v1/sprints/sprint-04/capacity").json()[0]["availableMinutes"]
        assert reduced < before
        requested = http.post(
            f"/api/v1/leaves/{leave_id}/cancel", headers=headers, json={"version": 2}
        )
        assert requested.status_code == 200, requested.text
        assert requested.json()["status"] == "CANCELLATION_REQUESTED"
        assert (
            http.get("/api/v1/sprints/sprint-04/capacity").json()[0]["availableMinutes"] == reduced
        )
        headers = authenticate(http)
        assert (
            http.post(
                f"/api/v1/leaves/{leave_id}/cancellation-decision",
                headers=headers,
                json={"version": 3, "approve": False},
            ).json()["status"]
            == "APPROVED"
        )
        headers = authenticate(http, "sam@example.test")
        assert (
            http.post(
                f"/api/v1/leaves/{leave_id}/cancel", headers=headers, json={"version": 4}
            ).status_code
            == 200
        )
        assert (
            http.post(
                f"/api/v1/leaves/{leave_id}/cancellation-decision",
                headers=headers,
                json={"version": 5, "approve": True},
            ).status_code
            == 403
        )
        headers = authenticate(http)
        cancelled = http.post(
            f"/api/v1/leaves/{leave_id}/cancellation-decision",
            headers=headers,
            json={"version": 5, "approve": True},
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "CANCELLED"
        headers = authenticate(http, "sam@example.test")
        assert (
            http.get("/api/v1/sprints/sprint-04/capacity").json()[0]["availableMinutes"] == before
        )
