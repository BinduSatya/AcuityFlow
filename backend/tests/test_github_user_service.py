"""Delegated GitHub credentials remain encrypted and scoped to the acting user."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config import Settings
from app.github_auth_service import link_user
from app.github_user_service import (
    accessible_repositories,
    authorized_repo,
    save_credentials,
    user_token,
)
from app.main import create_app
from app.store import JsonStore
from tests.test_core import SEED, authenticate


def test_credentials_are_encrypted_and_refreshed_for_linked_user(tmp_path, monkeypatch):
    store = JsonStore(SEED, tmp_path / "state.json", "synthetic-password-123")
    user = store.snapshot()["tables"]["users"][0]
    key = Fernet.generate_key().decode()
    link_user(store, user["id"], "123", "octocat")
    save_credentials(
        store,
        user["id"],
        {
            "id": "123",
            "access_token": "original-access",
            "refresh_token": "original-refresh",
            "expires_in": 3600,
            "refresh_token_expires_in": 100000,
        },
        key,
    )
    assert "original-access" not in (tmp_path / "state.json").read_text()
    assert "original-refresh" not in (tmp_path / "state.json").read_text()
    actor = {"userId": user["id"]}
    assert user_token(store, actor, key, "client", "secret") == "original-access"

    with store.transaction() as tables:
        tables["users"][0]["github_credentials"]["access_expires_at"] = (
            datetime.now(UTC) - timedelta(seconds=1)
        ).isoformat()

    def refresh(url, **kwargs):
        assert kwargs["data"]["refresh_token"] == "original-refresh"
        return httpx.Response(
            200,
            json={
                "access_token": "renewed-access",
                "refresh_token": "renewed-refresh",
                "expires_in": 3600,
                "refresh_token_expires_in": 100000,
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr("app.github_user_service.httpx.post", refresh)
    assert user_token(store, actor, key, "client", "secret") == "renewed-access"
    assert "renewed-refresh" not in (tmp_path / "state.json").read_text()


def test_repository_discovery_only_returns_app_installations(monkeypatch):
    def request(token, method, path, **kwargs):
        assert token == "user-token"
        assert method == "GET"
        if path == "/user/installations":
            return {"installations": [{"id": 42}]}
        assert path == "/user/installations/42/repositories"
        return {
            "repositories": [
                {
                    "id": 7,
                    "full_name": "owner/visible",
                    "html_url": "https://github.com/owner/visible",
                }
            ]
        }

    monkeypatch.setattr("app.github_user_service.github_request", request)
    assert [row["id"] for row in accessible_repositories("user-token")] == [7]
    assert authorized_repo("user-token", 7)["fullName"] == "owner/visible"
    with pytest.raises(HTTPException) as denied:
        authorized_repo("user-token", 8)
    assert denied.value.status_code == 403


def test_user_routes_use_the_acting_users_token_and_installation(tmp_path, monkeypatch):
    key = Fernet.generate_key().decode()
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        github_token_encryption_key=key,
    )
    calls = []

    def request(token, method, path, **kwargs):
        assert token == "octocat-token"
        calls.append((method, path, kwargs.get("body")))
        if path == "/user/installations":
            return {"installations": [{"id": 42}]}
        if path == "/user/installations/42/repositories":
            return {"repositories": [{"id": 7, "full_name": "owner/repo"}]}
        return {"number": 5, "title": "New issue"}

    monkeypatch.setattr("app.github_user_service.github_request", request)
    with TestClient(create_app(settings)) as client:
        store = client.app.state.store
        user_id = store.snapshot()["tables"]["users"][0]["id"]
        link_user(store, user_id, "123", "octocat")
        save_credentials(
            store,
            user_id,
            {
                "id": "123",
                "access_token": "octocat-token",
                "refresh_token": "refresh-token",
                "expires_in": 3600,
                "refresh_token_expires_in": 100000,
            },
            key,
        )
        csrf = authenticate(client)
        repositories = client.get("/api/v1/github/repositories")
        assert repositories.status_code == 200
        assert repositories.json()[0]["fullName"] == "owner/repo"
        issue = client.post(
            "/api/v1/github/repositories/7/issues",
            headers=csrf,
            json={"title": "New issue", "body": "Details"},
        )
        assert issue.status_code == 201
        assert (
            "POST",
            "/repos/owner/repo/issues",
            {"title": "New issue", "body": "Details"},
        ) in calls
        denied = client.post(
            "/api/v1/github/repositories/8/issues", headers=csrf, json={"title": "Should fail"}
        )
        assert denied.status_code == 403

        authenticate(client, "mira@example.test")
        assert client.get("/api/v1/github/repositories").status_code == 403
