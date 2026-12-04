from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_single_use_local_invitation_activates_non_login_employee(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        assert (
            http.post(
                "/api/v1/auth/login",
                json={"email": "taylor@example.test", "password": "synthetic-password-123"},
            ).status_code
            == 401
        )
        headers = authenticate(http)
        issued = http.post(
            "/api/v1/invitations",
            headers=headers,
            json={"employee_id": "emp-c4", "role": "CONTRIBUTOR"},
        )
        assert issued.status_code == 201, issued.text
        invitation = issued.json()
        assert invitation["delivery"] == "LOCAL_ONLY"
        assert (
            http.post(
                "/api/v1/invitations",
                headers=headers,
                json={"employee_id": "emp-c4", "role": "CONTRIBUTOR"},
            ).status_code
            == 409
        )
        inspected = http.get(f"/api/v1/invitations/{invitation['demoToken']}")
        assert inspected.status_code == 200
        assert inspected.json()["email"] == "taylor@example.test"
        assert (
            http.post(
                f"/api/v1/invitations/{invitation['demoToken']}/accept",
                headers=headers,
                json={"email": "other@example.test", "password": "private-new-password"},
            ).status_code
            == 403
        )
        accepted = http.post(
            f"/api/v1/invitations/{invitation['demoToken']}/accept",
            headers=headers,
            json={"email": "taylor@example.test", "password": "private-new-password"},
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["employeeId"] == "emp-c4"
        assert http.get(f"/api/v1/invitations/{invitation['demoToken']}").status_code == 404
        login = http.post(
            "/api/v1/auth/login",
            json={"email": "taylor@example.test", "password": "private-new-password"},
        )
        assert login.status_code == 200
        assert login.json()["role"] == "CONTRIBUTOR"


def test_admin_adds_person_and_issues_invitation(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        created = http.post(
            "/api/v1/employees",
            headers=headers,
            json={"name": "New Colleague", "email": "NEW@example.test"},
        )
        assert created.status_code == 201, created.text
        person = created.json()
        assert person["email"] == "new@example.test"
        assert person["status"] == "NOT_INVITED"
        assert (
            http.post(
                "/api/v1/employees",
                headers=headers,
                json={"name": "Duplicate", "email": "new@example.test"},
            ).status_code
            == 409
        )
        issued = http.post(
            "/api/v1/invitations",
            headers=headers,
            json={"employee_id": person["id"], "role": "CONTRIBUTOR"},
        )
        assert issued.status_code == 201, issued.text
        visible = http.get("/api/v1/employees").json()
        assert next(row for row in visible if row["id"] == person["id"])["pendingInvite"] is True
        accepted = http.post(
            f"/api/v1/invitations/{issued.json()['demoToken']}/accept",
            headers=headers,
            json={"email": "new@example.test", "password": "private-new-password"},
        )
        assert accepted.status_code == 200, accepted.text
        assert http.get("/api/v1/employees").json()[-1]["pendingInvite"] is False
