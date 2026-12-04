import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


class Repository:
    def __init__(self):
        self.issues = {}
        self.permission = "write"
        self.collaborator_id = 17
        self.lose_create_response = False
        self.reject_update = False
        self.patch_count = 0

    def respond(self, request):
        path = request.url.path
        if path == "/user":
            assert request.headers["Authorization"] == "Bearer account-proof"
            return httpx.Response(200, json={"id": 17, "login": "demo-user"})
        assert request.headers["Authorization"] == "Bearer server-token"
        if path == "/repos/acme/tools":
            return httpx.Response(200, json={"id": 45, "full_name": "acme/tools"})
        if path == "/repos/acme/tools/collaborators/demo-user/permission":
            return httpx.Response(
                200, json={"permission": self.permission, "user": {"id": self.collaborator_id}}
            )
        if path == "/repos/acme/tools/issues":
            if request.method == "GET":
                return httpx.Response(200, json=list(self.issues.values()))
            assert request.method == "POST"
            number = len(self.issues) + 1
            issue = {
                "id": number + 100,
                "number": number,
                "state": "open",
                "updated_at": "2026-12-02T09:00:00Z",
                **json.loads(request.content),
            }
            self.issues[number] = issue
            if self.lose_create_response:
                raise httpx.ReadTimeout("response lost")
            return httpx.Response(201, json=issue)
        issue = self.issues[int(path.rsplit("/", 1)[-1])]
        if request.method == "GET":
            return httpx.Response(200, json=issue, headers={"ETag": '"issue-v1"'})
        assert request.method == "PATCH"
        assert request.headers["if-match"] == '"issue-v1"'
        self.patch_count += 1
        if self.reject_update:
            return httpx.Response(403)
        issue.update(json.loads(request.content))
        return httpx.Response(200, json=issue)


@pytest.fixture
def github(tmp_path, monkeypatch):
    repo = Repository()

    def client(token):
        return httpx.Client(
            base_url="https://api.github.com",
            headers={"Authorization": f"Bearer {token}"},
            transport=httpx.MockTransport(repo.respond),
        )

    monkeypatch.setattr("app.github_service._client", client)
    config = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        github_token="server-token",
    )
    with TestClient(create_app(config)) as http:
        headers = authenticate(http)
        conn = http.post(
            "/api/v1/integrations/github",
            headers=headers,
            json={"project_id": "proj-gh", "owner": "acme", "repo": "tools", "enable_writes": True},
        )
        assert conn.status_code == 201, conn.text
        yield http, repo, headers, conn.json()["connectionId"]


def bind_identity(http, connection, headers, employee="emp-admin"):
    url = f"/api/v1/integrations/{connection}/identities/{employee}"
    response = http.put(
        url, headers=headers, json={"login": "demo-user", "proof_token": "account-proof"}
    )
    assert response.status_code == 200, response.text


def test_create_and_update_require_both_scopes_and_provider_acknowledgement(github):
    http, repo, headers, connection = github
    info = next(c for c in http.get("/api/v1/integrations").json() if c["id"] == connection)
    assert info["mode"] == "GITHUB" and info["capabilities"]["write_tickets"]
    payload = {
        "project_id": "proj-gh",
        "connection_id": connection,
        "title": "Integration test",
        "description": "Details",
    }
    headers = {**headers, "Idempotency-Key": "one-request"}
    assert http.post("/api/v1/tickets", headers=headers, json=payload).status_code == 403
    auth = {"login": "wrong-user", "proof_token": "account-proof"}
    assert (
        http.put(
            f"/api/v1/integrations/{connection}/identities/emp-admin", headers=headers, json=auth
        ).status_code
        == 403
    )
    bind_identity(http, connection, headers)
    assert (
        http.post(
            "/api/v1/tickets", headers={"x-csrf-token": headers["x-csrf-token"]}, json=payload
        ).status_code
        == 422
    )
    repo.permission = "read"
    assert http.post("/api/v1/tickets", headers=headers, json=payload).status_code == 403
    repo.permission = "write"
    repo.collaborator_id = 12345
    assert http.post("/api/v1/tickets", headers=headers, json=payload).status_code == 403
    assert not repo.issues
    repo.collaborator_id = 17
    response = http.post("/api/v1/tickets", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    ticket = response.json()
    assert (ticket["sync"], ticket["description"], ticket["createdBy"]) == (
        "GITHUB",
        "Details",
        "emp-admin",
    )
    assert http.post("/api/v1/tickets", headers=headers, json=payload).json()["id"] == ticket["id"]
    assert (
        http.post(
            "/api/v1/tickets", headers=headers, json={**payload, "title": "Different"}
        ).status_code
        == 409
    )
    assert len(repo.issues) == 1
    url = f"/api/v1/tickets/{ticket['id']}"
    assert (
        http.patch(url, headers=headers, json={"version": 1, "status": "BLOCKED"}).status_code
        == 422
    )
    repo.reject_update = True
    patch = {"version": 1, "status": "DONE", "description": "Resolved"}
    assert http.patch(url, headers=headers, json=patch).status_code == 403
    assert http.get(url).json()["version"] == 1
    repo.reject_update = False
    updated = http.patch(url, headers=headers, json=patch)
    assert updated.status_code == 200, updated.text
    assert (updated.json()["status"], updated.json()["version"], updated.json()["description"]) == (
        "DONE",
        2,
        "Resolved",
    )
    assert http.patch(url, headers=headers, json=patch).status_code == 409
    repo.issues[1]["title"] = "Changed on GitHub in the same second"
    assert (
        http.patch(url, headers=headers, json={"version": 2, "title": "Other"}).status_code == 409
    )
    assert repo.patch_count == 2
    state = http.app.state.store.snapshot()["tables"]
    assert "account-proof" not in json.dumps(state)
    assert [
        r["actor_employee_id"] for r in state["ticket_events"] if r["ticket_id"] == ticket["id"]
    ] == ["emp-admin", "emp-admin"]
    assert [r["action"] for r in state["audit_events"] if r["entity_id"] == ticket["id"]] == [
        "GITHUB_TICKET_CREATED",
        "GITHUB_TICKET_UPDATED",
    ]
    synced = http.post(f"/api/v1/integrations/{connection}/sync", headers=headers)
    assert synced.status_code == 200 and synced.json()["updated"] == 1
    assert http.get(url).json()["title"] == repo.issues[1]["title"]
    headers = authenticate(http, "daniel@example.test")
    assert (
        http.patch(url, headers=headers, json={"version": 2, "title": "Outside"}).status_code == 404
    )


def test_ambiguous_creation_is_reconciled_without_a_second_remote_post(github):
    http, repo, headers, connection = github
    bind_identity(http, connection, headers)
    headers = {**headers, "Idempotency-Key": "response-timeout"}
    payload = {"project_id": "proj-gh", "title": "Reconcile me"}
    repo.lose_create_response = True
    assert http.post("/api/v1/tickets", headers=headers, json=payload).status_code == 502
    assert http.post("/api/v1/tickets", headers=headers, json=payload).status_code == 409
    synced = http.post(f"/api/v1/integrations/{connection}/sync", headers=headers)
    assert synced.status_code == 200 and synced.json()["created"] == 1
    completed = http.post("/api/v1/tickets", headers=headers, json=payload)
    assert completed.status_code == 201, completed.text
    assert completed.json()["createdBy"] == "emp-admin" and len(repo.issues) == 1


def test_session_write_rejection_uses_the_documented_error_envelope(github):
    http, _, headers, _ = github
    payload = {"project_id": "proj-manual", "title": "CSRF check"}
    for request_headers, message in (
        ({}, "CSRF rejected"),
        ({**headers, "origin": "https://invalid.example"}, "Origin rejected"),
    ):
        response = http.post("/api/v1/tickets", headers=request_headers, json=payload)
        assert response.status_code == 403 and response.json() == {
            "code": "HTTP_403",
            "message": message,
        }


def test_github_create_headers_are_allowed_by_browser_cors(github):
    http, _, _, _ = github
    response = http.options(
        "/api/v1/tickets",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-token,idempotency-key",
        },
    )
    assert response.status_code == 200, response.text
    assert "idempotency-key" in response.headers["access-control-allow-headers"].lower()
