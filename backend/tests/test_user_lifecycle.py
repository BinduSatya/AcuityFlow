"""Admin add/remove lifecycle on the legacy store: deactivation, role change, invitation revocation."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def build(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    return create_app(settings)


def directory(http, employee_id):
    listing = http.get("/api/v1/employees")
    assert listing.status_code == 200, listing.text
    return next(row for row in listing.json() if row["id"] == employee_id)


def test_deactivation_removes_access_and_reactivation_requires_a_new_invitation(tmp_path):
    with TestClient(build(tmp_path)) as http:
        headers = authenticate(http)
        disabled = http.patch(
            "/api/v1/employees/emp-c1/status",
            headers=headers,
            json={"status": "INACTIVE", "reason": "Left the company"},
        )
        assert disabled.status_code == 200, disabled.text
        assert disabled.json()["status"] == "INACTIVE"
        assert disabled.json()["role"] is None
        assert directory(http, "emp-c1")["status"] == "INACTIVE"

        # The disabled account can no longer authenticate.
        assert (
            http.post(
                "/api/v1/auth/login",
                json={"email": "mira@example.test", "password": "synthetic-password-123"},
            ).status_code
            == 401
        )

        # Reactivation restores the directory record but not access.
        restored = http.patch(
            "/api/v1/employees/emp-c1/status",
            headers=headers,
            json={"status": "ACTIVE", "reason": "Rejoined"},
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()["status"] == "NOT_INVITED"
        assert restored.json()["role"] is None
        assert (
            http.post(
                "/api/v1/auth/login",
                json={"email": "mira@example.test", "password": "synthetic-password-123"},
            ).status_code
            == 401
        )

        # A fresh invitation is the only way back in. The login account itself survived
        # deactivation, so re-accepting confirms the existing credential rather than setting
        # a new one; a wrong password is refused.
        issued = http.post(
            "/api/v1/invitations",
            headers=headers,
            json={"employee_id": "emp-c1", "role": "CONTRIBUTOR"},
        )
        assert issued.status_code == 201, issued.text
        token = issued.json()["demoToken"]
        assert (
            http.post(
                f"/api/v1/invitations/{token}/accept",
                headers=headers,
                json={"email": "mira@example.test", "password": "not-the-real-password"},
            ).status_code
            == 401
        )
        accepted = http.post(
            f"/api/v1/invitations/{token}/accept",
            headers=headers,
            json={"email": "mira@example.test", "password": "synthetic-password-123"},
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["role"] == "CONTRIBUTOR"
        assert directory(http, "emp-c1")["status"] == "ACTIVE"
        assert (
            http.post(
                "/api/v1/auth/login",
                json={"email": "mira@example.test", "password": "synthetic-password-123"},
            ).status_code
            == 200
        )


def test_deactivation_ends_the_live_session_of_the_disabled_member(tmp_path):
    with TestClient(build(tmp_path)) as http:
        member = TestClient(http.app)
        authenticate(member, email="mira@example.test")
        assert member.get("/api/v1/me").status_code == 200

        headers = authenticate(http)
        assert (
            http.patch(
                "/api/v1/employees/emp-c1/status",
                headers=headers,
                json={"status": "INACTIVE", "reason": "Offboarded"},
            ).status_code
            == 200
        )
        assert member.get("/api/v1/me").status_code == 401


def test_project_owners_must_hand_over_before_deactivation(tmp_path):
    with TestClient(build(tmp_path)) as http:
        headers = authenticate(http)
        refused = http.patch(
            "/api/v1/employees/emp-m1/status",
            headers=headers,
            json={"status": "INACTIVE", "reason": "Offboarded"},
        )
        assert refused.status_code == 409, refused.text
        assert directory(http, "emp-m1")["status"] == "ACTIVE"


def test_administrators_cannot_disable_or_reassign_themselves(tmp_path):
    with TestClient(build(tmp_path)) as http:
        headers = authenticate(http)
        assert (
            http.patch(
                "/api/v1/employees/emp-admin/status",
                headers=headers,
                json={"status": "INACTIVE", "reason": "Mistake"},
            ).status_code
            == 403
        )
        assert (
            http.patch(
                "/api/v1/employees/emp-admin/role",
                headers=headers,
                json={"role": "CONTRIBUTOR", "reason": "Mistake"},
            ).status_code
            == 403
        )


def test_non_admins_cannot_change_status_or_roles(tmp_path):
    with TestClient(build(tmp_path)) as http:
        headers = authenticate(http, email="priya@example.test")
        assert (
            http.patch(
                "/api/v1/employees/emp-c1/status",
                headers=headers,
                json={"status": "INACTIVE", "reason": "Not mine to do"},
            ).status_code
            == 403
        )
        assert (
            http.patch(
                "/api/v1/employees/emp-c1/role",
                headers=headers,
                json={"role": "MANAGER", "reason": "Not mine to do"},
            ).status_code
            == 403
        )


def test_role_change_applies_and_forces_a_fresh_login(tmp_path):
    with TestClient(build(tmp_path)) as http:
        member = TestClient(http.app)
        authenticate(member, email="jordan@example.test")
        assert member.get("/api/v1/me").json()["role"] == "CONTRIBUTOR"

        headers = authenticate(http)
        promoted = http.patch(
            "/api/v1/employees/emp-c5/role",
            headers=headers,
            json={"role": "MANAGER", "reason": "Took over the squad"},
        )
        assert promoted.status_code == 200, promoted.text
        assert promoted.json()["role"] == "MANAGER"
        assert member.get("/api/v1/me").status_code == 401

        member.cookies.clear()
        authenticate(member, email="jordan@example.test")
        assert member.get("/api/v1/me").json()["role"] == "MANAGER"


def test_role_change_rejects_unknown_roles_and_members_without_access(tmp_path):
    with TestClient(build(tmp_path)) as http:
        headers = authenticate(http)
        assert (
            http.patch(
                "/api/v1/employees/emp-c5/role",
                headers=headers,
                json={"role": "OWNER", "reason": "Invalid"},
            ).status_code
            == 422
        )
        # emp-c4 has never accepted an invitation, so there is no membership to move.
        assert (
            http.patch(
                "/api/v1/employees/emp-c4/role",
                headers=headers,
                json={"role": "MANAGER", "reason": "No membership"},
            ).status_code
            == 404
        )
        assert (
            http.patch(
                "/api/v1/employees/does-not-exist/role",
                headers=headers,
                json={"role": "MANAGER", "reason": "Missing"},
            ).status_code
            == 404
        )


def test_revoking_an_invitation_makes_its_token_unusable(tmp_path):
    with TestClient(build(tmp_path)) as http:
        headers = authenticate(http)
        issued = http.post(
            "/api/v1/invitations",
            headers=headers,
            json={"employee_id": "emp-c4", "role": "CONTRIBUTOR"},
        )
        assert issued.status_code == 201, issued.text
        invitation = issued.json()
        assert directory(http, "emp-c4")["pendingInvite"] is True

        revoked = http.post(
            f"/api/v1/invitations/{invitation['id']}/revoke",
            headers=headers,
            json={"reason": "Sent to the wrong person"},
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["state"] == "REVOKED"
        assert directory(http, "emp-c4")["pendingInvite"] is False

        assert http.get(f"/api/v1/invitations/{invitation['demoToken']}").status_code == 404
        assert (
            http.post(
                f"/api/v1/invitations/{invitation['demoToken']}/accept",
                headers=headers,
                json={"email": "taylor@example.test", "password": "private-new-password"},
            ).status_code
            == 404
        )
        # Revoking twice is rejected, and a replacement invitation can be issued.
        assert (
            http.post(
                f"/api/v1/invitations/{invitation['id']}/revoke",
                headers=headers,
                json={"reason": "Already gone"},
            ).status_code
            == 404
        )
        assert (
            http.post(
                "/api/v1/invitations",
                headers=headers,
                json={"employee_id": "emp-c4", "role": "CONTRIBUTOR"},
            ).status_code
            == 201
        )


def test_deactivation_revokes_outstanding_invitations_and_project_grants(tmp_path):
    app = build(tmp_path)
    with TestClient(app) as http:
        headers = authenticate(http)
        issued = http.post(
            "/api/v1/invitations",
            headers=headers,
            json={"employee_id": "emp-c4", "role": "CONTRIBUTOR"},
        )
        assert issued.status_code == 201, issued.text
        assert (
            http.patch(
                "/api/v1/employees/emp-c4/status",
                headers=headers,
                json={"status": "INACTIVE", "reason": "Offer withdrawn"},
            ).status_code
            == 200
        )
        assert http.get(f"/api/v1/invitations/{issued.json()['demoToken']}").status_code == 404

        tables = app.state.store.snapshot()["tables"]
        assert all(
            grant.get("valid_to") is not None
            for grant in tables["project_memberships"]
            if grant["employee_id"] == "emp-c4"
        )
        actions = {row["action"] for row in tables["audit_events"] if row["entity_id"] == "emp-c4"}
        assert "EMPLOYEE_DEACTIVATED" in actions


def test_non_admins_cannot_revoke_invitations(tmp_path):
    with TestClient(build(tmp_path)) as http:
        admin_headers = authenticate(http)
        issued = http.post(
            "/api/v1/invitations",
            headers=admin_headers,
            json={"employee_id": "emp-c4", "role": "CONTRIBUTOR"},
        )
        assert issued.status_code == 201, issued.text
        http.cookies.clear()
        member_headers = authenticate(http, email="priya@example.test")
        assert (
            http.post(
                f"/api/v1/invitations/{issued.json()['id']}/revoke",
                headers=member_headers,
                json={"reason": "Not mine to do"},
            ).status_code
            == 403
        )
