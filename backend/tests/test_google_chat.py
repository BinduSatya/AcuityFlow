import json

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import (
    chat_bedrock,
    chat_clarification,
    chat_work_data,
    google_chat,
    relational_github_user,
)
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
    manager_queries = []

    def current_tickets(request, config, email, *, closed):
        queries.append((email, closed))
        if closed:
            return "Your closed ticket: Finish the dashboard"
        return "Your open ticket: Fix the dashboard"

    monkeypatch.setattr(google_chat, "_current_tickets", current_tickets)
    monkeypatch.setattr(
        google_chat,
        "_ticket_count",
        lambda request, email: "You have 7 assigned tickets: 3 open and 4 closed.",
    )

    def team_tickets(request, config, email, lookup):
        team_queries.append((email, lookup.employee, lookup.status, lookup.project))
        return "Team ticket: Review sprint work"

    monkeypatch.setattr(google_chat, "_team_tickets", team_tickets)

    def pending_reviews(request, email, project):
        review_queries.append((email, project))
        return "Pending feedback for Mohan"

    monkeypatch.setattr(google_chat, "_pending_reviews", pending_reviews)

    def project_managers(request, email, lookup):
        manager_queries.append((email, lookup.employee, lookup.project))
        return "Daniel manages Amarnadh in Atlas Operations."

    monkeypatch.setattr(google_chat, "_project_managers", project_managers)
    app = FastAPI()
    app.include_router(
        chat_router(
            Settings(
                google_chat_endpoint_url=AUDIENCE,
                google_chat_invoker_email=INVOKER,
                google_chat_users={"employee@example.com": "12345"},
                google_chat_bedrock_model_id="",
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
        event["chat"]["messagePayload"]["message"]["text"] = "how many tickets do I have"
        assert "7 assigned tickets: 3 open and 4 closed" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = "hi"
        assert "Hi! I can help" in client.post(PATH, json=event).text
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
        event["chat"]["messagePayload"]["message"]["text"] = (
            "What tickets did Mohan work on in Atlas Operations?"
        )
        assert "Review sprint work" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = "Whose reviews in my team are pending?"
        assert "Pending feedback for Mohan" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = (
            "Who is the manager of Amarnadh in Atlas Operations?"
        )
        assert "Daniel manages Amarnadh" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = "Who is my manager?"
        assert "Daniel manages Amarnadh" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = (
            "Show pending reviews in Atlas Operations."
        )
        assert "Pending feedback for Mohan" in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["message"]["text"] = f"Show {'x' * 255}'s open tickets"
        assert client.post(PATH, json=event).status_code == 200
        event["chat"]["messagePayload"]["message"]["text"] = (
            "Show pending reviews in Atlas Operations."
        )
        event["chat"]["messagePayload"]["space"]["spaceType"] = "SPACE"
        assert "Pending feedback for Mohan" not in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["space"]["spaceType"] = "DIRECT_MESSAGE"
        event["chat"]["user"]["name"] = "users/87654"
        assert "link your account" in client.post(PATH, json=event).text
    assert queries == [("employee@example.com", False), ("employee@example.com", True)]
    assert team_queries == [
        ("employee@example.com", None, "open", "Atlas Operations"),
        ("employee@example.com", "Mohan", "closed", "Atlas Operations"),
        ("employee@example.com", "Mohan", "open", "Atlas Operations"),
    ]
    assert review_queries == [
        ("employee@example.com", None),
        ("employee@example.com", "Atlas Operations"),
    ]
    assert manager_queries == [
        ("employee@example.com", "Amarnadh", "Atlas Operations"),
        ("employee@example.com", None, None),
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


def test_bedrock_dispatches_supported_lookups_for_the_mapped_sender(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(
        id_token,
        "verify_oauth2_token",
        lambda *args, **kwargs: {"email": INVOKER, "email_verified": True},
    )
    client_factory = Mock()
    converse = client_factory.return_value.converse
    converse.return_value = {
        "output": {
            "message": {
                "content": [
                    {
                        "text": json.dumps(
                            {
                                "lookups": [
                                    {
                                        "kind": "worked_tickets",
                                        "employee": "Karthik",
                                        "project": "Keen",
                                    },
                                    {"kind": "pending_reviews", "project": "Keen"},
                                ]
                            }
                        )
                    }
                ]
            }
        }
    }
    monkeypatch.setattr(chat_bedrock.boto3, "client", client_factory)
    structured_reply = converse.return_value
    converse.side_effect = [
        structured_reply,
        {
            "output": {
                "message": {"content": [{"text": "Work history and Pending manager feedback"}]}
            }
        },
        {"output": {"message": {"content": [{"text": '{"lookups":[{"kind":"delete_ticket"}]}'}]}}},
    ]
    tickets = Mock(return_value="Work history")
    reviews = Mock(return_value="Pending manager feedback")
    monkeypatch.setattr(google_chat, "_team_tickets", tickets)
    monkeypatch.setattr(google_chat, "_pending_reviews", reviews)
    app = FastAPI()
    app.include_router(
        chat_router(
            Settings(
                google_chat_endpoint_url=AUDIENCE,
                google_chat_invoker_email=INVOKER,
                google_chat_users={"manager@example.com": "12345"},
                google_chat_bedrock_model_id="test-inference-profile",
                google_chat_bedrock_region="us-west-2",
            )
        )
    )
    question = "How has Karthik been contributing in Keen and what reviews do I still owe there?"
    event = {
        "chat": {
            "user": {"name": "users/12345"},
            "messagePayload": {
                "space": {"spaceType": "DIRECT_MESSAGE"},
                "message": {"text": question},
            },
        }
    }
    with TestClient(app, headers={"Authorization": "Bearer trusted"}) as client:
        response = client.post(PATH, json=event)
        assert "Work history" in response.text and "Pending manager feedback" in response.text
        assert tickets.call_args.args[2] == reviews.call_args.args[1] == "manager@example.com"
        assert tickets.call_args.args[3].employee == "Karthik"
        assert reviews.call_args.args[2] == "Keen"
        assert client_factory.call_args.kwargs["region_name"] == "us-west-2"
        assert converse.call_args.kwargs["modelId"] == "test-inference-profile"
        assert converse.call_args_list[0].kwargs["messages"] == [
            {"role": "user", "content": [{"text": question}]}
        ]
        assert json.loads(converse.call_args_list[1].kwargs["messages"][0]["content"][0]["text"])[
            "records"
        ] == (["Work history", "Pending manager feedback"])
        assert "Work history" not in client.post(PATH, json=event).text
        event["chat"]["messagePayload"]["space"]["spaceType"] = "SPACE"
        client.post(PATH, json=event)
        event["chat"]["messagePayload"]["space"]["spaceType"] = "DIRECT_MESSAGE"
        event["chat"]["user"]["name"] = "users/87654"
        client.post(PATH, json=event)
    assert converse.call_count == 3
    assert tickets.call_count == reviews.call_count == 1


def test_chat_notification_uses_workspace_hash_routes():
    origin = "https://work.example.test/"
    assignment = {"kind": "assignment", "title": "Ticket", "item_id": "ticket-1"}
    review = {"kind": "review", "title": "Employee", "context": "Project", "deadline": "Friday"}

    assert google_chat._message(assignment, origin).endswith("/#/work-items/ticket-1")
    assert google_chat._message(review, origin).endswith("/#/reviews")


def test_show_only_parses_employee_name_without_the_qualifier():
    lookup = google_chat._chat_lookup("SHOW ONLY Amarnadh's TICKETS")

    assert lookup is not None
    assert lookup.kind == "team_tickets"
    assert lookup.employee == "Amarnadh"


def test_chat_resumes_the_original_question_after_employee_choice(monkeypatch):
    from unittest.mock import MagicMock

    monkeypatch.setattr(
        id_token,
        "verify_oauth2_token",
        lambda *args, **kwargs: {"email": INVOKER, "email_verified": True},
    )
    pool = MagicMock()
    conn = pool.connection.return_value.__enter__.return_value
    monkeypatch.setattr(chat_clarification, "native_pool", lambda _: pool)
    choices = [
        ("Amarnadh One", "one@example.com"),
        ("Amarnadh Two", "two@example.com"),
    ]
    lookup = chat_bedrock.ChatLookup(
        kind="worked_tickets", employee="Amarnadh", project="Atlas Operations"
    )
    conn.execute.return_value.fetchone.return_value = (lookup.model_dump(), choices)
    lookups = []

    def team_tickets(request, config, email, question):
        lookups.append((email, question))
        if question.employee == "Amarnadh":
            raise chat_clarification.AmbiguousEmployee(choices)
        return f"Completed tickets for {question.employee}"

    monkeypatch.setattr(google_chat, "_team_tickets", team_tickets)
    app = FastAPI()
    app.include_router(
        chat_router(
            Settings(
                google_chat_endpoint_url=AUDIENCE,
                google_chat_invoker_email=INVOKER,
                google_chat_users={"manager@example.com": "12345"},
                google_chat_bedrock_model_id="",
            )
        )
    )
    event = {
        "chat": {
            "user": {"name": "users/12345"},
            "messagePayload": {
                "space": {"spaceType": "DIRECT_MESSAGE"},
                "message": {"text": "What tickets did Amarnadh work on in Atlas Operations?"},
            },
        }
    }
    with TestClient(app, headers={"Authorization": "Bearer trusted"}) as client:
        response = client.post(PATH, json=event)
        assert "1. Amarnadh One" in response.text and "2. Amarnadh Two" in response.text
        event["chat"]["messagePayload"]["message"]["text"] = "2"
        assert "Completed tickets for two@example.com" in client.post(PATH, json=event).text
    assert lookups == [
        ("manager@example.com", lookup),
        ("manager@example.com", lookup.model_copy(update={"employee": "two@example.com"})),
    ]
    assert conn.execute.call_args_list[-2].args[1] == ("12345", "manager@example.com")


def test_pr_lookup_requires_project_scope_and_uses_viewers_github_token(monkeypatch):
    from unittest.mock import MagicMock, Mock

    pool = MagicMock()
    conn = pool.connection.return_value.__enter__.return_value
    rows = conn.execute.return_value
    monkeypatch.setattr(chat_work_data, "native_pool", lambda _: pool)
    token = Mock(return_value="mock-user-token")
    monkeypatch.setattr(relational_github_user, "_token", token)
    github_client = MagicMock()
    monkeypatch.setattr(chat_work_data.httpx, "Client", github_client)
    github = github_client.return_value.__enter__.return_value
    github.get.return_value.json.return_value = [
        {"user": {"login": "reviewer"}, "state": "APPROVED", "body": "private review text"}
    ]
    lookup = chat_bedrock.ChatLookup(kind="pull_request_reviews", number=17, project="Keen")
    settings = Settings()
    rows.fetchall.return_value = []
    assert "No linked GitHub repository" in chat_work_data.pull_requests(
        None, settings, "manager@example.com", lookup
    )
    token.assert_not_called()
    rows.fetchall.return_value = [("viewer-id", "Keen", "team/keen", "repo-id", "project-id")]
    reply = chat_work_data.pull_requests(None, settings, "manager@example.com", lookup)
    token.assert_called_once_with(pool, "viewer-id", settings)
    github.get.assert_called_once_with("/repos/team/keen/pulls/17/reviews", params={"per_page": 12})
    assert "reviewer | APPROVED" in reply
    assert "private review text" not in reply
