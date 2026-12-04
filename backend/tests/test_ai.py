from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_deterministic_chat_uses_current_state(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        query = {"project_id": "proj-manual", "question": "Which tickets are blocked?"}
        first = http.post("/api/v1/ai/messages", headers=headers, json=query)
        assert first.status_code == 200, first.text
        assert first.json()["citations"] == []
        ticket = http.post(
            "/api/v1/tickets",
            headers=headers,
            json={"project_id": "proj-manual", "title": "Deployment blocker"},
        ).json()
        changed = http.patch(
            f"/api/v1/tickets/{ticket['id']}",
            headers=headers,
            json={
                "version": 1,
                "status": "BLOCKED",
                "blocker_reason": "Waiting on test environment",
            },
        )
        assert changed.status_code == 200, changed.text
        second = http.post(
            "/api/v1/ai/messages",
            headers=headers,
            json={**query, "conversation_id": first.json()["conversationId"]},
        )
        assert ticket["id"] in second.json()["answer"]
        assert second.json()["citations"] == [{"type": "ticket", "id": ticket["id"]}]
        assert second.json()["mode"] == "DETERMINISTIC"
        risk = http.post(
            "/api/v1/ai/messages",
            headers=headers,
            json={**query, "question": "What puts delivery at risk?"},
        )
        assert risk.status_code == 200, risk.text
        assert "1 blocked ticket(s)" in risk.json()["answer"]
        assert {"type": "ticket", "id": ticket["id"]} in risk.json()["citations"]


def test_chat_conversation_owner_and_insufficiency(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "priya@example.test")
        created = http.post(
            "/api/v1/ai/messages",
            headers=headers,
            json={"project_id": "proj-gh", "question": "Predict everyone's intentions"},
        )
        assert created.status_code == 200, created.text
        assert created.json()["citations"] == []
        assert "do not support" in created.json()["answer"]
        headers = authenticate(http, "mira@example.test")
        denied = http.post(
            "/api/v1/ai/messages",
            headers=headers,
            json={
                "project_id": "proj-gh",
                "question": "My tasks",
                "conversation_id": created.json()["conversationId"],
            },
        )
        assert denied.status_code == 404
        assert http.get("/api/v1/ai/conversations").json() == []
