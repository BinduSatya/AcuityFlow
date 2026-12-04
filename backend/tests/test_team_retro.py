from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_manager_team_retro_excludes_private_reflection_and_drafts(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        url = "/api/v1/sprints/sprint-03/team-retro"
        headers = authenticate(http, "mira@example.test")
        assert http.get(url, headers=headers).status_code == 404
        headers = authenticate(http, "priya@example.test")
        response = http.get(url, headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["submittedEmployeeCount"] == 1
        assert body["expectedEmployeeCount"] == 5
        assert body["missingEmployeeCount"] == 4
        assert body["outcomes"]["totalTickets"] == 3
        assert body["outcomes"]["closedTickets"] == 2
        assert body["outcomes"]["spilloverTickets"] == 1
        assert body["outcomes"]["missingSpilloverReasons"] == 0
        assert {row["id"] for row in body["responses"]} >= {"rr-achievements", "rr-team"}
        assert all(row["question"] != "private_reflection" for row in body["responses"])
        assert all(row["text"] for row in body["responses"])
        headers = authenticate(http, "daniel@example.test")
        assert http.get(url, headers=headers).status_code == 404


def test_manager_assigns_retro_action_and_owner_completes_after_close(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        base = "/api/v1/retro-actions"
        body = {
            "retro_id": "retro-team",
            "title": "Publish the ticket handoff checklist",
            "owner_employee_id": "emp-c1",
            "due_date": "2026-12-16",
        }
        headers = authenticate(http, "mira@example.test")
        assert http.post(base, headers=headers, json=body).status_code == 404
        headers = authenticate(http, "priya@example.test")
        assert (
            http.post(
                base, headers=headers, json={**body, "owner_employee_id": "emp-m2"}
            ).status_code
            == 422
        )
        created = http.post(base, headers=headers, json=body)
        assert created.status_code == 201, created.text
        action = created.json()
        assert action["title"] == body["title"]
        assert action["status"] == "TODO"
        assert action["version"] == 1
        url = f"{base}/{action['id']}"
        headers = authenticate(http, "leo@example.test")
        assert (
            http.patch(url, headers=headers, json={"status": "DONE", "version": 1}).status_code
            == 404
        )
        assert http.get(f"{url}/history").status_code == 404
        headers = authenticate(http, "mira@example.test")
        assert any(item["id"] == action["id"] for item in http.get(base).json())
        changed = http.patch(url, headers=headers, json={"status": "IN_PROGRESS", "version": 1})
        assert changed.status_code == 200, changed.text
        assert changed.json()["version"] == 2
        assert (
            http.patch(url, headers=headers, json={"status": "DONE", "version": 1}).status_code
            == 409
        )
        done = http.patch(url, headers=headers, json={"status": "DONE", "version": 2})
        assert done.status_code == 200, done.text
        assert done.json()["version"] == 3
        assert done.json()["completed_at"]
        assert http.patch(url, headers=headers, json={"status": "DONE"}).json() == done.json()
        history = http.get(f"{url}/history").json()
        assert [e["after"]["status"] for e in history] == ["TODO", "IN_PROGRESS", "DONE"]
        assert [e["actor_id"] for e in history] == ["emp-m1", "emp-c1", "emp-c1"]
        assert history[2]["before"]["version"] == 2


def test_retro_can_submit_on_project_local_end_date(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        demo_now="2026-12-10T20:00:00+00:00",
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "mira@example.test")
        retro = http.post(
            "/api/v1/retrospectives", headers=headers, json={"sprint_id": "sprint-04"}
        ).json()
        url = f"/api/v1/retrospectives/{retro['id']}"
        saved = http.put(
            f"{url}/responses/achievements",
            headers=headers,
            json={"version": 1, "response_text": "Reviewed the sprint handoff."},
        )
        submitted = http.post(
            f"{url}/submit", headers=headers, json={"version": saved.json()["retroVersion"]}
        )
        assert submitted.status_code == 200, submitted.text


def test_actions_are_private_to_their_organisation(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        email = "other-org@example.test"
        signup = http.post(
            "/api/v1/auth/signup",
            json={
                "email": email,
                "name": "Other Admin",
                "organisation_name": "Other org",
            },
        )
        verified = http.post(
            "/api/v1/auth/verify-email",
            json={
                "token": signup.json()["verification"]["demoToken"],
                "email": email,
                "password": settings.demo_password,
            },
        )
        assert verified.status_code == 200, verified.text
        headers = authenticate(http, email)
        assert http.get("/api/v1/retro-actions").json() == []
        assert http.get("/api/v1/retro-actions/ra-1/history").status_code == 404
        assert (
            http.patch(
                "/api/v1/retro-actions/ra-1", headers=headers, json={"status": "DONE"}
            ).status_code
            == 404
        )
        assert (
            http.post(
                "/api/v1/retro-actions",
                headers=headers,
                json={
                    "retro_id": "retro-team",
                    "title": "Restricted",
                    "owner_employee_id": "emp-c1",
                    "due_date": "2026-12-21",
                },
            ).status_code
            == 404
        )
