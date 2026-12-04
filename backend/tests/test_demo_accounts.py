from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

DEMO_PASSWORD = "AcuityFlowDemo!2026"
ACCOUNTS = (
    ("admin@example.test", "ADMIN", "emp-admin", {"proj-gh", "proj-manual"}),
    ("priya@example.test", "MANAGER", "emp-m1", {"proj-gh"}),
    ("daniel@example.test", "MANAGER", "emp-m2", {"proj-manual"}),
    ("mira@example.test", "CONTRIBUTOR", "emp-c1", {"proj-gh", "proj-manual"}),
    ("leo@example.test", "CONTRIBUTOR", "emp-c2", {"proj-gh", "proj-manual"}),
    ("sam@example.test", "CONTRIBUTOR", "emp-c3", {"proj-gh", "proj-manual"}),
    ("taylor@example.test", "CONTRIBUTOR", "emp-c4", {"proj-gh", "proj-manual"}),
    ("jordan@example.test", "CONTRIBUTOR", "emp-c5", {"proj-gh", "proj-manual"}),
)


def login(http, email):
    response = http.post("/api/v1/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    assert response.status_code == 200, response.text
    return response.json(), {"x-csrf-token": http.cookies["af_csrf"]}


def test_all_eight_default_demo_accounts_log_in_with_role_scoped_projects_and_work(tmp_path):
    settings = Settings(
        demo_password=DEMO_PASSWORD,
        seed_file="data/seed/acuityflow_demo_8_users.json",
        runtime_file=tmp_path / "state.json",
    )
    with TestClient(create_app(settings)) as http:
        for email, role, employee_id, project_ids in ACCOUNTS:
            principal, headers = login(http, email)
            assert principal["role"] == role
            assert principal["employeeId"] == employee_id
            projects = http.get("/api/v1/projects", headers=headers)
            assert projects.status_code == 200, projects.text
            assert {row["id"] for row in projects.json()} == project_ids
            tickets = http.get("/api/v1/tickets", headers=headers)
            assert tickets.status_code == 200, tickets.text
            assert {row["projectId"] for row in tickets.json()} == project_ids
            if role == "CONTRIBUTOR":
                for project_id in project_ids:
                    assert any(
                        row["projectId"] == project_id and employee_id in row["assigneeIds"]
                        for row in tickets.json()
                    )
            reviews = http.get("/api/v1/reviews", headers=headers)
            assert reviews.status_code == 200, reviews.text
            assert any(
                row["cycle_id"] == "cycle-dec-demo"
                and (row["employee_id"] == employee_id if role == "CONTRIBUTOR" else True)
                for row in reviews.json()
            )

        _, headers = login(http, "priya@example.test")
        assert (
            http.get("/api/v1/dashboard?project_id=proj-manual", headers=headers).status_code == 404
        )
        assert (
            http.put(
                "/api/v1/tickets/t-manual-2/assignees",
                headers=headers,
                json={"version": 1, "employee_ids": ["emp-c1", "emp-c2"]},
            ).status_code
            == 404
        )
        _, headers = login(http, "daniel@example.test")
        assert http.get("/api/v1/dashboard?project_id=proj-gh", headers=headers).status_code == 404
        assigned = http.put(
            "/api/v1/tickets/t-manual-2/assignees",
            headers=headers,
            json={"version": 1, "employee_ids": ["emp-c1", "emp-c2"]},
        )
        assert assigned.status_code == 200, assigned.text
        _, headers = login(http, "jordan@example.test")
        changed = http.patch(
            "/api/v1/tickets/t-manual-6",
            headers=headers,
            json={"version": 1, "status": "DONE"},
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["status"] == "DONE"
