import hashlib
import hmac
import json

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.github_service import connect_repository, sync_repository
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_github_issue_sync_and_signed_webhook(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        github_token="test-token",
        github_webhook_secret="test-secret",
    )
    issue = {
        "id": 12345,
        "number": 7,
        "title": "Imported issue",
        "body": "Details",
        "state": "open",
        "updated_at": "2026-12-01T10:00:00Z",
        "created_at": "2026-11-30T10:00:00Z",
        "html_url": "https://github.com/acme/service/issues/7",
    }

    def respond(request):
        if request.url.path == "/repos/acme/service":
            return httpx.Response(
                200,
                json={
                    "id": 999,
                    "full_name": "acme/service",
                    "html_url": "https://github.com/acme/service",
                },
            )
        assert request.url.path == "/repos/acme/service/issues"
        assert request.url.params["state"] == "all"
        return httpx.Response(200, json=[issue, {**issue, "id": 23456, "pull_request": {}}])

    client = httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(respond))
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        actor = http.get("/api/v1/me").json()
        store = http.app.state.store
        project_before = next(
            row for row in http.get("/api/v1/projects").json() if row["id"] == "proj-gh"
        )
        assert project_before["providerType"] == "GITHUB"
        assert project_before["provider"] == "SIMULATED"
        assert (
            http.post(
                "/api/v1/integrations/github",
                headers=headers,
                json={"project_id": "proj-gh", "owner": "..", "repo": "service"},
            ).status_code
            == 422
        )
        connected = connect_repository(
            store, actor, "proj-gh", "acme", "service", "test-token", client
        )
        connection_id = connected["connectionId"]
        project_after = next(
            row for row in http.get("/api/v1/projects").json() if row["id"] == "proj-gh"
        )
        assert project_after["provider"] == "GITHUB"
        first = sync_repository(store, actor, connection_id, "test-token", client)
        assert first["created"] == 1
        assert first["ignored"] == 1
        assert sync_repository(store, actor, connection_id, "test-token", client)["unchanged"] == 1
        imported = next(
            row
            for row in http.get("/api/v1/tickets?project_id=proj-gh").json()
            if row["title"] == "Imported issue"
        )
        assert imported["status"] == "TODO"
        assert (
            http.patch(
                f"/api/v1/tickets/{imported['id']}",
                headers=headers,
                json={"version": 1, "title": "Local edit"},
            ).status_code
            == 403
        )
        payload = {
            "repository": {"id": 999},
            "issue": {**issue, "state": "closed", "updated_at": "2026-12-02T10:00:00Z"},
        }
        raw = json.dumps(payload).encode()
        signature = "sha256=" + hmac.new(b"test-secret", raw, hashlib.sha256).hexdigest()
        url = f"/api/v1/integrations/{connection_id}/webhook"
        webhook_headers = {
            "X-GitHub-Delivery": "delivery-1",
            "X-GitHub-Event": "issues",
            "X-Hub-Signature-256": signature,
        }
        http.cookies.clear()
        assert (
            http.post(
                url, content=raw, headers={**webhook_headers, "X-Hub-Signature-256": "bad"}
            ).status_code
            == 401
        )
        wrong_repo = json.dumps({**payload, "repository": {"id": 1000}}).encode()
        wrong_signature = (
            "sha256=" + hmac.new(b"test-secret", wrong_repo, hashlib.sha256).hexdigest()
        )
        assert (
            http.post(
                url,
                content=wrong_repo,
                headers={**webhook_headers, "X-Hub-Signature-256": wrong_signature},
            ).status_code
            == 403
        )
        result = http.post(url, content=raw, headers=webhook_headers)
        assert result.status_code == 200, result.text
        assert result.json()["status"] == "UPDATED"
        assert http.post(url, content=raw, headers=webhook_headers).json()["status"] == "DUPLICATE"
        tickets = store.snapshot()["tables"]["tickets"]
        assert (
            next(row for row in tickets if row["id"] == imported["id"])["canonical_status"]
            == "DONE"
        )
