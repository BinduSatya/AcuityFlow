import json

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import google_chat
from app.config import Settings
from app.google_chat import CHAT_API, _send_message, chat_router, id_token

PATH = "/api/v2/integrations/google-chat/events"
AUDIENCE = "https://api.example.com" + PATH
INVOKER = "service-123@gcp-sa-gsuiteaddons.iam.gserviceaccount.com"


def test_chat_callback_checks_identity_and_replies_only_with_dm_user_id(monkeypatch):
    def verify(token, request, *, audience):
        assert audience == AUDIENCE
        return {
            "email": INVOKER if token == "trusted" else "other@example.com",
            "email_verified": True,
        }

    monkeypatch.setattr(id_token, "verify_oauth2_token", verify)
    app = FastAPI()
    app.include_router(
        chat_router(
            Settings(
                google_chat_endpoint_url=AUDIENCE,
                google_chat_invoker_email=INVOKER,
            )
        )
    )
    event = {
        "chat": {
            "user": {"name": "users/12345"},
            "messagePayload": {"space": {"type": "DM"}},
        }
    }
    with TestClient(app) as client:
        assert client.post(PATH, json=event).status_code == 401
        assert (
            client.post(PATH, json=event, headers={"Authorization": "Bearer other"}).status_code
            == 401
        )
        trusted = {"Authorization": "Bearer trusted"}
        response = client.post(PATH, json=event, headers=trusted)
        assert response.status_code == 200
        assert (
            "12345"
            in response.json()["hostAppDataAction"]["chatDataAction"]["createMessageAction"][
                "message"
            ]["text"]
        )
        event["chat"]["messagePayload"]["space"]["type"] = "ROOM"
        assert "12345" not in client.post(PATH, json=event, headers=trusted).text
        assert (
            client.post(
                PATH, json={"chat": {"removedFromSpacePayload": {}}}, headers=trusted
            ).json()
            == {}
        )


def test_delivery_targets_the_recipients_dm_and_reuses_idempotency_key():
    sent = []

    def dispatch(request):
        if request.method == "GET":
            assert request.url.path == "/v1/spaces:findDirectMessage"
            assert request.url.params["name"] == "users/12345"
            return httpx.Response(200, json={"name": "spaces/abc"})
        assert request.url.path == "/v1/spaces/abc/messages"
        assert json.loads(request.content) == {"text": "Deadline reminder"}
        sent.append((request.url.params["requestId"], request.url.params["messageId"]))
        return httpx.Response(200, json={})

    with httpx.Client(base_url=CHAT_API, transport=httpx.MockTransport(dispatch)) as client:
        _send_message(client, "12345", "review:abc", "Deadline reminder")
        _send_message(client, "12345", "review:abc", "Deadline reminder")
    assert len(sent) == 2
    assert sent[0] == sent[1]
    assert sent[0][1] == f"client-{sent[0][0]}"


def test_current_tickets_uses_only_the_mapped_sender_in_a_dm(monkeypatch):
    monkeypatch.setattr(
        id_token,
        "verify_oauth2_token",
        lambda *args, **kwargs: {"email": INVOKER, "email_verified": True},
    )
    queries = []
    team_queries = []
    review_queries = []

    def current_tickets(request, config, email, *, closed):
        queries.append((email, closed))
        if closed:
            return "Your closed ticket: Finish the dashboard"
        return "Your open ticket: Fix the dashboard"

    monkeypatch.setattr(google_chat, "_current_tickets", current_tickets)

    def team_tickets(request, config, email, query):
        team_queries.append((email, query["employee"], query["status"], query["project"]))
        return "Team ticket: Review sprint work"

    monkeypatch.setattr(google_chat, "_team_tickets", team_tickets)

    def pending_reviews(request, email, project):
        review_queries.append((email, project))
        return "Pending feedback for Mohan"

    monkeypatch.setattr(google_chat, "_pending_reviews", pending_reviews)
    app = FastAPI()
    app.include_router(
        chat_router(
            Settings(
                google_chat_endpoint_url=AUDIENCE,
                google_chat_invoker_email=INVOKER,
                google_chat_users={"employee@example.com": "12345"},
            )
        )
    )
    event = {
        "chat": {
            "user": {"name": "users/12345"},
            "messagePayload": {
                "space": {"spaceType": "DIRECT_MESSAGE"},
                "message": {"text": "What are my current tickets?"},
            },
        }
    }
    with TestClient(app, headers={"Authorization": "Bearer trusted"}) as client:
        assert "Fix the dashboard" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = "What are my closed tickets?"
        assert "Finish the dashboard" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = (
            "Show my team’s open tickets in Atlas Operations."
        )
        assert "Review sprint work" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = (
            "What are Mohan’s closed tasks in Atlas Operations?"
        )
        assert "Review sprint work" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = "Whose reviews in my team are pending?"
        assert "Pending feedback for Mohan" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = (
            "Show pending reviews in Atlas Operations."
        )
        assert "Pending feedback for Mohan" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["space"]["spaceType"] = "SPACE"
        assert "Pending feedback for Mohan" not in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["space"]["spaceType"] = "DIRECT_MESSAGE"
        event["chat"]["user"]["name"] = "users/87654"
        assert "link your account" in client.post(PATH, json=event).text
    assert queries == [("employee@example.com", False), ("employee@example.com", True)]
    assert team_queries == [
        ("employee@example.com", None, "open", "Atlas Operations"),
        ("employee@example.com", "Mohan", "closed", "Atlas Operations"),
    ]
    assert review_queries == [
        ("employee@example.com", None),
        ("employee@example.com", "Atlas Operations"),
    ]


def test_unmapped_ticket_assignment_is_queued_for_email(monkeypatch):
    from unittest.mock import MagicMock, Mock

    settings = Settings(
        google_app_password="test-secret",
        google_chat_service_account_json="",
        frontend_origin="https://work.example.test",
    )
    event = {
        "kind": "assignment",
        "email": "employee@example.test",
        "title": "Review sprint work",
        "item_id": "ticket-1",
        "event_key": "assignment:event-1",
    }
    pool = MagicMock()
    conn = pool.connection.return_value.__enter__.return_value
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.execute.return_value.fetchall.return_value = [event]
    enqueue = Mock()
    monkeypatch.setattr(google_chat, "enqueue_email", enqueue)

    google_chat.send_google_chat_notifications(pool, settings)

    enqueue.assert_called_once_with(
        conn,
        recipient="employee@example.test",
        subject="New AcuityFlow ticket assignment",
        text_body=(
            "You were assigned an issue: Review sprint work.\n"
            "https://work.example.test/#/work-items/ticket-1"
        ),
        dedup_key="chat-fallback:assignment:event-1",
    )
