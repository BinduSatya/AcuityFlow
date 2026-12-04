from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SEED = Path(__file__).resolve().parents[1] / "data/seed/acuityflow.json"


def _login(client, email):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "synthetic-password-123"},
    )
    assert response.status_code == 200, response.text
    return {"x-csrf-token": client.cookies["af_csrf"]}


def test_manual_ticket_assignment_comments_and_scope(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
    )
    with TestClient(create_app(settings)) as client:
        headers = _login(client, "admin@example.test")
        created = client.post(
            "/api/v1/tickets",
            headers=headers,
            json={"project_id": "proj-manual", "title": "Assign this task"},
        )
        assert created.status_code == 201, created.text
        ticket_id = created.json()["id"]
        url = f"/api/v1/tickets/{ticket_id}"
        bad = client.put(
            f"{url}/assignees",
            headers=headers,
            json={"version": 1, "employee_ids": ["emp-c2"]},
        )
        assert bad.status_code == 422
        assigned = client.put(
            f"{url}/assignees",
            headers=headers,
            json={"version": 1, "employee_ids": ["emp-c1", "emp-c5"]},
        )
        assert assigned.status_code == 200, assigned.text
        assert set(assigned.json()["assigneeIds"]) == {"emp-c1", "emp-c5"}
        assert assigned.json()["version"] == 2
        assert (
            client.put(
                f"{url}/assignees", headers=headers, json={"version": 1, "employee_ids": []}
            ).status_code
            == 409
        )
        headers = _login(client, "mira@example.test")
        assert (
            client.put(
                f"{url}/assignees", headers=headers, json={"version": 2, "employee_ids": []}
            ).status_code
            == 404
        )
        comment = client.post(f"{url}/comments", headers=headers, json={"body": "Ready to start"})
        assert comment.status_code == 201, comment.text
        assert comment.json()["ticketVersion"] == 3
        assert client.get(f"{url}/comments").json()[0]["body"] == "Ready to start"
        assert client.get(url).json()["version"] == 3
        assert (
            client.post(f"{url}/comments", headers=headers, json={"body": " "}).status_code == 422
        )
        assert client.get("/api/v1/tickets/t-142/comments").status_code == 409


def test_manual_ticket_dependencies_reject_cycles_and_enforce_scope(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
    )
    with TestClient(create_app(settings)) as client:
        headers = _login(client, "admin@example.test")
        ids = []
        for title in ("Task A", "Task B", "Task C"):
            created = client.post(
                "/api/v1/tickets",
                headers=headers,
                json={"project_id": "proj-manual", "title": title},
            )
            assert created.status_code == 201, created.text
            ids.append(created.json()["id"])
        a, b, c = ids
        headers = _login(client, "mira@example.test")
        assert client.get(f"/api/v1/tickets/{a}/dependencies", headers=headers).json() == []
        assert (
            client.post(
                f"/api/v1/tickets/{a}/dependencies",
                headers=headers,
                json={"version": 1, "blocked_by_id": b},
            ).status_code
            == 404
        )
        headers = _login(client, "admin@example.test")
        first = client.post(
            f"/api/v1/tickets/{a}/dependencies",
            headers=headers,
            json={"version": 1, "blocked_by_id": b},
        )
        assert first.status_code == 201, first.text
        assert first.json()["ticketVersion"] == 2
        assert (
            client.post(
                f"/api/v1/tickets/{a}/dependencies",
                headers=headers,
                json={"version": 1, "blocked_by_id": c},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/api/v1/tickets/{b}/dependencies",
                headers=headers,
                json={"version": 1, "blocked_by_id": c},
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/v1/tickets/{c}/dependencies",
                headers=headers,
                json={"version": 1, "blocked_by_id": a},
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"/api/v1/tickets/{a}/dependencies",
                headers=headers,
                json={"version": 2, "blocked_by_id": "t-142"},
            ).status_code
            == 422
        )
        assert len(client.get(f"/api/v1/tickets/{a}/dependencies").json()) == 1
        removed = client.request(
            "DELETE",
            f"/api/v1/tickets/{a}/dependencies/{first.json()['id']}",
            headers=headers,
            json={"version": 2},
        )
        assert removed.status_code == 200, removed.text
        assert removed.json()["ticketVersion"] == 3
        assert client.get(f"/api/v1/tickets/{a}/dependencies").json() == []
