from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_retro_private_reflection_and_action_after_closed_sprint(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        demo_now="2026-12-12T18:05:00+05:30",
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "mira@example.test")
        created = http.post(
            "/api/v1/retrospectives", headers=headers, json={"sprint_id": "sprint-04"}
        )
        assert created.status_code == 201, created.text
        retro_id = created.json()["id"]
        achievement = http.put(
            f"/api/v1/retrospectives/{retro_id}/responses/achievements",
            headers=headers,
            json={
                "version": 1,
                "response_text": "Completed validation work",
                "visibility": "MANAGER_SHARED",
            },
        )
        assert achievement.status_code == 200, achievement.text
        private = http.put(
            f"/api/v1/retrospectives/{retro_id}/responses/private_reflection",
            headers=headers,
            json={"version": 2, "response_text": "Private context", "visibility": "PRIVATE"},
        )
        assert private.status_code == 200, private.text
        submitted = http.post(
            f"/api/v1/retrospectives/{retro_id}/submit", headers=headers, json={"version": 3}
        )
        assert submitted.status_code == 200, submitted.text
        action = http.patch("/api/v1/retro-actions/ra-1", headers=headers, json={"status": "DONE"})
        assert action.status_code == 200, action.text
        assert action.json()["status"] == "DONE"
        assert any(row["id"] == "ra-1" for row in http.get("/api/v1/retro-actions").json())
        headers = authenticate(http, "priya@example.test")
        visible = http.get(f"/api/v1/retrospectives/{retro_id}")
        assert visible.status_code == 200
        assert [row["question_key"] for row in visible.json()["responses"]] == ["achievements"]
        evidence = http.get("/api/v1/evidence?employee_id=emp-c1&start_date=2026-12-12").json()
        assert any(row["summary"] == "Completed validation work" for row in evidence)
        assert all(row["summary"] != "Private context" for row in evidence)
