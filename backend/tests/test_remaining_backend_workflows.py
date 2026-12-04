from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def client_settings(tmp_path):
    return Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
    )


def test_signup_requires_single_use_email_verification(tmp_path):
    with TestClient(create_app(client_settings(tmp_path))) as http:
        signup = http.post(
            "/api/v1/auth/signup",
            json={
                "name": "New Admin",
                "email": "newadmin@example.test",
                "organisation_name": "New Organisation",
            },
        )
        assert signup.status_code == 201, signup.text
        token = signup.json()["verification"]["demoToken"]
        assert (
            http.post(
                "/api/v1/auth/login",
                json={"email": "newadmin@example.test", "password": "private-new-password"},
            ).status_code
            == 401
        )
        assert (
            http.post(
                "/api/v1/auth/verify-email",
                json={
                    "token": token,
                    "email": "wrong@example.test",
                    "password": "private-new-password",
                },
            ).status_code
            == 403
        )
        verified = http.post(
            "/api/v1/auth/verify-email",
            json={
                "token": token,
                "email": "newadmin@example.test",
                "password": "private-new-password",
            },
        )
        assert verified.status_code == 200, verified.text
        assert verified.json()["role"] == "ADMIN"
        assert (
            http.post(
                "/api/v1/auth/verify-email",
                json={
                    "token": token,
                    "email": "newadmin@example.test",
                    "password": "private-new-password",
                },
            ).status_code
            == 404
        )
        login = http.post(
            "/api/v1/auth/login",
            json={"email": "newadmin@example.test", "password": "private-new-password"},
        )
        assert login.status_code == 200, login.text
        assert login.json()["organisationId"] == signup.json()["organisationId"]


def test_bulk_invitations_are_atomic(tmp_path):
    with TestClient(create_app(client_settings(tmp_path))) as http:
        headers = authenticate(http)
        invalid = http.post(
            "/api/v1/invitations/bulk",
            headers=headers,
            json={
                "invitations": [
                    {"employee_id": "emp-c4", "role": "CONTRIBUTOR"},
                    {"employee_id": "missing", "role": "CONTRIBUTOR"},
                ]
            },
        )
        assert invalid.status_code == 404
        issued = http.post(
            "/api/v1/invitations/bulk",
            headers=headers,
            json={"invitations": [{"employee_id": "emp-c4", "role": "CONTRIBUTOR"}]},
        )
        assert issued.status_code == 201, issued.text
        assert len(issued.json()) == 1
        assert issued.json()[0]["demoToken"]
        assert (
            http.post(
                "/api/v1/invitations/bulk",
                headers=headers,
                json={
                    "invitations": [
                        {"employee_id": "emp-c4", "role": "CONTRIBUTOR"},
                        {"employee_id": "emp-c4", "role": "MANAGER"},
                    ]
                },
            ).status_code
            == 422
        )


def test_closed_sprint_reopens_with_audit_and_can_close_again(tmp_path):
    with TestClient(create_app(client_settings(tmp_path))) as http:
        headers = authenticate(http)
        created = http.post(
            "/api/v1/sprints",
            headers=headers,
            json={
                "project_id": "proj-manual",
                "name": "Correction sprint",
                "start_date": "2026-11-30",
                "end_date": "2026-12-02",
                "release_date": "2026-12-02",
            },
        )
        assert created.status_code == 201, created.text
        sprint_id = created.json()["id"]
        assert http.post(f"/api/v1/sprints/{sprint_id}/start", headers=headers).status_code == 200
        closed = http.post(f"/api/v1/sprints/{sprint_id}/close", headers=headers, json={})
        assert closed.status_code == 200, closed.text
        version = closed.json()["sprint"]["version"]
        assert (
            http.post(
                f"/api/v1/sprints/{sprint_id}/reopen",
                headers=headers,
                json={"version": version - 1, "reason": "Fix closure"},
            ).status_code
            == 409
        )
        reopened = http.post(
            f"/api/v1/sprints/{sprint_id}/reopen",
            headers=headers,
            json={"version": version, "reason": "Fix closure"},
        )
        assert reopened.status_code == 200, reopened.text
        assert reopened.json()["state"] == "ACTIVE"
        assert reopened.json()["closure_version"] == 1
        reclosed = http.post(f"/api/v1/sprints/{sprint_id}/close", headers=headers, json={})
        assert reclosed.status_code == 200, reclosed.text
        assert reclosed.json()["sprint"]["closure_version"] == 2
