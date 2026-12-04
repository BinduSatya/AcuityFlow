"""GitHub App authorization must link an existing account before sign-in."""

from urllib.parse import parse_qs, urlparse

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.config import Settings
from app.github_auth_service import exchange_user
from app.main import create_app
from tests.test_core import SEED, authenticate


def _start(client, intent="login"):
    response = client.get(f"/api/v1/auth/github/start?intent={intent}", follow_redirects=False)
    assert response.status_code == 307
    url = urlparse(response.headers["location"])
    assert url.hostname == "github.com"
    params = parse_qs(url.query)
    assert params["client_id"] == ["test-client-id"]
    assert params["code_challenge_method"] == ["S256"]
    assert params["scope"] == ["offline_access"]
    return params["state"][0]


def test_github_link_then_login(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.main.exchange_user",
        lambda *_: {
            "id": "12345",
            "login": "octocat",
            "access_token": "user-token",
            "refresh_token": "refresh-token",
            "expires_in": 28800,
            "refresh_token_expires_in": 15897600,
        },
    )
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        github_client_id="test-client-id",
        github_client_secret="test-client-secret",
        github_callback_url="http://localhost:8000/api/v1/auth/github/callback",
        github_token_encryption_key=Fernet.generate_key().decode(),
    )
    with TestClient(create_app(settings)) as client:
        state = _start(client)
        unlinked = client.get(
            f"/api/v1/auth/github/callback?code=one&state={state}", follow_redirects=False
        )
        assert "github_auth=error" in unlinked.headers["location"]
        assert client.get("/api/v1/me").status_code == 401

        csrf = authenticate(client)
        state = _start(client, "link")
        linked = client.get(
            f"/api/v1/auth/github/callback?code=two&state={state}", follow_redirects=False
        )
        assert "github_auth=linked" in linked.headers["location"]
        assert client.get("/api/v1/me").json()["email"] == "admin@example.test"

        assert client.post("/api/v1/auth/logout", headers=csrf).status_code == 204
        state = _start(client)
        signed_in = client.get(
            f"/api/v1/auth/github/callback?code=three&state={state}", follow_redirects=False
        )
        assert "github_auth=signed_in" in signed_in.headers["location"]
        assert client.get("/api/v1/me").json()["email"] == "admin@example.test"


def test_github_rejects_state_and_changed_session(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.main.exchange_user",
        lambda *_: {
            "id": "12345",
            "login": "octocat",
            "access_token": "user-token",
            "refresh_token": "refresh-token",
            "expires_in": 28800,
            "refresh_token_expires_in": 15897600,
        },
    )
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        github_client_id="test-client-id",
        github_client_secret="test-client-secret",
        github_callback_url="http://localhost:8000/api/v1/auth/github/callback",
        github_token_encryption_key=Fernet.generate_key().decode(),
    )
    with TestClient(create_app(settings)) as client:
        authenticate(client)
        _start(client, "link")
        invalid = client.get(
            "/api/v1/auth/github/callback?code=one&state=wrong", follow_redirects=False
        )
        assert "github_auth=error" in invalid.headers["location"]
        assert client.app.state.store.snapshot()["tables"]["users"][0].get("github_user_id") is None

        state = _start(client, "link")
        authenticate(client, "mira@example.test")
        changed = client.get(
            f"/api/v1/auth/github/callback?code=two&state={state}", follow_redirects=False
        )
        assert "github_auth=error" in changed.headers["location"]
        assert all(
            not user.get("github_user_id")
            for user in client.app.state.store.snapshot()["tables"]["users"]
        )


def test_github_code_exchange_uses_server_secret_and_user_id():
    def respond(request):
        if request.url.path == "/login/oauth/access_token":
            form = parse_qs(request.content.decode())
            assert form["client_id"] == ["test-client-id"]
            assert form["client_secret"] == ["test-client-secret"]
            assert form["code_verifier"] == ["verifier"]
            return httpx.Response(
                200,
                json={
                    "access_token": "temporary-user-token",
                    "refresh_token": "refresh-token",
                    "expires_in": 28800,
                },
            )
        assert request.url.path == "/user"
        assert request.headers["authorization"] == "Bearer temporary-user-token"
        return httpx.Response(200, json={"id": 12345, "login": "octocat"})

    assert exchange_user(
        "code",
        "verifier",
        "test-client-id",
        "test-client-secret",
        "http://localhost:8000/api/v1/auth/github/callback",
        httpx.MockTransport(respond),
    ) == {
        "id": "12345",
        "login": "octocat",
        "access_token": "temporary-user-token",
        "refresh_token": "refresh-token",
        "expires_in": 28800,
        "refresh_token_expires_in": None,
    }
