"""GitHub App install step for the native /api/v2 GitHub connection."""

from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import github_user_service, relational_github_user
from app.config import Settings
from app.github_user_service import app_install_url, has_installation
from app.relational_github_user import native_github_user_router
from app.relational_identity import NativeActor
from app.relational_identity_routes import native_actor, native_pool


def test_install_url_uses_public_app_slug():
    assert app_install_url("acuityflow") == "https://github.com/apps/acuityflow/installations/new"
    assert app_install_url("  acuity-flow  ") == (
        "https://github.com/apps/acuity-flow/installations/new"
    )


def test_install_url_is_disabled_for_blank_or_unsafe_slug():
    assert app_install_url("") is None
    assert app_install_url("   ") is None
    assert app_install_url("evil.example/../x") is None
    assert app_install_url("-leading-dash") is None


def test_has_installation_reads_total_count(monkeypatch):
    calls = []

    def fake_request(token, method, path, *, body=None, params=None):
        calls.append((token, method, path, params))
        return {"total_count": responses.pop(0), "installations": []}

    responses = [0, 2]
    monkeypatch.setattr(github_user_service, "github_request", fake_request)
    assert has_installation("user-token") is False
    assert has_installation("user-token") is True
    assert calls[0] == ("user-token", "GET", "/user/installations", {"per_page": 1})


def test_has_installation_treats_unexpected_response_as_none(monkeypatch):
    monkeypatch.setattr(github_user_service, "github_request", lambda *args, **kwargs: [])
    assert has_installation("user-token") is False


def _client():
    app = FastAPI()
    settings = Settings(frontend_origin="https://flow.example", github_app_slug="acuityflow")
    app.include_router(native_github_user_router(settings))
    return TestClient(app, follow_redirects=False)


def test_setup_url_returns_user_to_github_page():
    response = _client().get(
        "/api/v2/github/setup", params={"installation_id": "1", "setup_action": "install"}
    )
    assert response.status_code == 307
    assert response.headers["location"] == "https://flow.example/?github_auth=installed#/github"


def test_setup_url_reports_pending_organization_approval():
    response = _client().get("/api/v2/github/setup", params={"setup_action": "request"})
    assert response.headers["location"] == (
        "https://flow.example/?github_auth=install_requested#/github"
    )


@pytest.mark.parametrize(("kind", "qualifier"), [("issues", "issue"), ("pulls", "pull-request")])
def test_personal_work_uses_the_linked_token_and_filters_to_installed_repos(
    monkeypatch, kind, qualifier
):
    client = _client()
    actor = NativeActor(uuid4(), "user@example.test", "User", (), ())
    pool = object()
    client.app.dependency_overrides[native_actor] = lambda: actor
    client.app.dependency_overrides[native_pool] = lambda: pool

    def token(actual_pool, user_id, _settings):
        assert actual_pool is pool
        assert user_id == actor.user_id
        return "linked-token"

    def request(user_token, method, path, *, params):
        assert user_token == "linked-token"
        assert method == "GET"
        if path == "/user/installations":
            return {"installations": [{"id": 42}]}
        if path == "/user/installations/42/repositories":
            return {"repositories": [{"id": 7, "full_name": "Owner/Repo"}]}
        assert path == "/search/issues"
        assert params["q"] == f"is:{qualifier} (author:@me OR assignee:@me)"
        assert params["advanced_search"] == "true"
        assert params["page"] == 2
        return {
            "total_count": 201,
            "items": [
                {"id": 12, "repository_url": "https://api.github.com/repos/other/repo"},
                {
                    "id": 13,
                    "number": 3,
                    "title": "My work",
                    "state": "open",
                    "html_url": "https://github.com/owner/repo/issues/3",
                    "repository_url": "https://api.github.com/repos/owner/repo",
                },
            ],
        }

    monkeypatch.setattr(relational_github_user, "_token", token)
    monkeypatch.setattr(github_user_service, "github_request", request)
    response = client.get(f"/api/v2/github/my-work/{kind}?page=2")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "items": [
            {
                "id": 13,
                "number": 3,
                "title": "My work",
                "state": "open",
                "url": "https://github.com/owner/repo/issues/3",
                "repository": "Owner/Repo",
            }
        ],
        "hasMore": True,
        "incomplete": False,
    }


def test_repository_work_loads_issues_and_pulls_across_installations(monkeypatch):
    client = _client()
    actor = NativeActor(uuid4(), "user@example.test", "User", (), ())
    client.app.dependency_overrides[native_actor] = lambda: actor
    client.app.dependency_overrides[native_pool] = object
    monkeypatch.setattr(relational_github_user, "_token", lambda *_: "linked-token")

    def request(token, method, path, *, params):
        assert token == "linked-token"
        assert method == "GET"
        if path == "/user/installations":
            return {"installations": [{"id": 1}, {"id": 2}]}
        if path == "/user/installations/1/repositories":
            return {"repositories": [{"id": 7, "full_name": "personal/repo"}]}
        if path == "/user/installations/2/repositories":
            return {"repositories": [{"id": 8, "full_name": "org/private", "private": True}]}
        assert params == {"state": "all", "per_page": 30, "page": 1}
        issue = {"number": 3, "title": "Teammate issue", "html_url": "https://github.example/issue"}
        pull = {"number": 4, "title": "Teammate PR", "html_url": "https://github.example/pull"}
        if path == "/repos/personal/repo/issues":
            return [issue, {**pull, "pull_request": {}}]
        if path in {"/repos/personal/repo/pulls", "/repos/org/private/pulls"}:
            return [pull]
        assert path == "/repos/org/private/issues"
        raise HTTPException(403, "Issues permission required")

    monkeypatch.setattr(github_user_service, "github_request", request)
    response = client.get(
        "/api/v2/github/repository-work?repository_id=7&repository_id=8&repository_id=9"
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    personal, organisation = response.json()
    assert personal["name"] == "personal/repo"
    assert [item["title"] for item in personal["issues"]["items"]] == ["Teammate issue"]
    assert [item["title"] for item in personal["pulls"]["items"]] == ["Teammate PR"]
    assert organisation["name"] == "org/private"
    assert organisation["issues"] == {"items": [], "error": "Issues permission required"}
    assert [item["title"] for item in organisation["pulls"]["items"]] == ["Teammate PR"]
