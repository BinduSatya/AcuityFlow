"""GitHub App install step for the native /api/v2 GitHub connection."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import github_user_service
from app.config import Settings
from app.github_user_service import app_install_url, has_installation
from app.relational_github_user import native_github_user_router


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
