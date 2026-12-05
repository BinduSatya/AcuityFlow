import json
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import relational_chat as chat
from app.config import Settings


def test_bedrock_rewrite_keeps_lookup_in_same_authorized_project(monkeypatch):
    project_id, ticket_id = uuid4(), uuid4()
    permit = True
    lookups = []
    prompts = []

    def secured(request, permission, action):
        assert permission == "work.read"
        if not permit:
            raise HTTPException(404, "Project not found")
        return action(None, None)

    def project_answer(conn, actor, actual_project_id, payload):
        assert actual_project_id == project_id
        lookups.append(payload.question)
        if len(lookups) == 1:
            return chat.ChatAnswer(answer=chat.HELP, sources=[])
        return chat.ChatAnswer(
            answer="1 matching ticket. Payment issue · blocked",
            sources=[
                chat.ChatSource(
                    id=ticket_id, kind="ticket", title="Payment issue", status="blocked"
                )
            ],
        )

    def converse(config, model, prompt, message):
        assert model == "test-model"
        prompts.append(message)
        return (
            "Find blocked tickets about payment"
            if len(prompts) == 1
            else "The payment issue is blocked."
        )

    monkeypatch.setattr(chat, "secured", secured)
    monkeypatch.setattr(chat, "project_answer", project_answer)
    monkeypatch.setattr(chat, "converse", converse)
    app = FastAPI()
    app.include_router(chat.native_chat_router(Settings(chatbot_bedrock_model_id="test-model")))
    with TestClient(app) as client:
        path = f"/api/v2/projects/{project_id}/chat"
        question = {"question": "What's holding up payments?"}
        result = client.post(path, json=question)
        assert result.status_code == 200
        assert result.headers["cache-control"] == "no-store"
        assert result.json()["answer"] == "The payment issue is blocked."
        assert result.json()["sources"][0]["id"] == str(ticket_id)
        assert lookups == [question["question"], "Find blocked tickets about payment"]
        assert "Payment issue · blocked" in json.loads(prompts[-1])["records"]
        permit = False
        assert client.post(path, json=question).status_code == 404
        assert len(prompts) == 2
