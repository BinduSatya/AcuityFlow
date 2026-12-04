from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_business_events_use_fixed_demo_date_while_session_uses_real_expiry(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        demo_now="2026-12-03T18:05:00+05:30",
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        ticket = http.post(
            "/api/v1/tickets",
            headers=headers,
            json={"project_id": "proj-manual", "title": "Business day event"},
        ).json()
        assigned = http.put(
            f"/api/v1/tickets/{ticket['id']}/assignees",
            headers=headers,
            json={"version": 1, "employee_ids": ["emp-c1"]},
        )
        changed = http.patch(
            f"/api/v1/tickets/{ticket['id']}",
            headers=headers,
            json={"version": assigned.json()["version"], "status": "DONE"},
        )
        assert changed.status_code == 200, changed.text
        answer = http.post(
            "/api/v1/ai/messages",
            headers=headers,
            json={"project_id": "proj-manual", "question": "What was completed today?"},
        )
        assert answer.status_code == 200, answer.text
        assert ticket["id"] in answer.json()["answer"]
        headers = authenticate(http, "mira@example.test")
        evidence = http.get("/api/v1/evidence").json()
        assert any(
            row["ticket_id"] == ticket["id"] and row["occurred_at"].startswith("2026-12-03")
            for row in evidence
        )
