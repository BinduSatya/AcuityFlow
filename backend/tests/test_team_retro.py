from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_manager_team_retro_excludes_private_reflection_and_drafts(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        url = "/api/v1/sprints/sprint-03/team-retro"
        headers = authenticate(http, "mira@example.test")
        assert http.get(url, headers=headers).status_code == 404
        headers = authenticate(http, "priya@example.test")
        response = http.get(url, headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["submittedEmployeeCount"] == 1
        assert {row["id"] for row in body["responses"]} >= {"rr-achievements", "rr-team"}
        assert all(row["question"] != "private_reflection" for row in body["responses"])
        assert all(row["text"] for row in body["responses"])
        headers = authenticate(http, "daniel@example.test")
        assert http.get(url, headers=headers).status_code == 404
