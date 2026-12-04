from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import JsonStore
from tests.test_core import SEED, authenticate


def payload(**changes):
    return {
        "name": "December early review",
        "template_id": "tpl-1",
        "employee_ids": ["emp-c1", "emp-c5"],
        "period_start": "2026-12-01",
        "period_end": "2026-12-02",
        "submission_start": "2026-12-03",
        "submission_deadline": "2026-12-08",
        "reviewer_deadline": "2026-12-10",
        "approval_deadline": "2026-12-12",
        "timezone": "Asia/Kolkata",
        **changes,
    }


def test_admin_cycle_creates_historical_reviewers_forms_and_exception(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        created = http.post("/api/v1/review-cycles", headers=headers, json=payload())
        assert created.status_code == 201, created.text
        cycle_id = created.json()["cycle"]["id"]
        assert created.json()["cycle"]["state"] == "ACTIVE"
        assert created.json()["assignmentCount"] == 2
        assert created.json()["unresolvedEmployeeIds"] == ["emp-c5"]
        assert (
            http.post("/api/v1/review-cycles", headers=headers, json=payload()).status_code == 409
        )
        assert (
            http.post(
                "/api/v1/review-cycles",
                headers=headers,
                json=payload(name="Invalid", period_end="2026-12-04"),
            ).status_code
            == 422
        )
        rows = JsonStore(SEED, settings.runtime_file, settings.demo_password).snapshot()["tables"]
        assignments = [row for row in rows["review_assignments"] if row["cycle_id"] == cycle_id]
        assert {row["reviewer_id"] for row in assignments} == {"emp-m1", "emp-m2"}
        assert sum(row["reviewer_weight"] for row in assignments) == 100
        project_scopes = {
            row["assignment_id"]: row["project_id"]
            for row in rows["review_assignment_projects"]
            if row["assignment_id"] in {assignment["id"] for assignment in assignments}
        }
        assert len(project_scopes) == 2
        assert set(project_scopes.values()) == {"proj-gh", "proj-manual"}
        assert (
            len(
                [
                    form
                    for form in rows["review_forms"]
                    if form["assignment_id"] in {row["id"] for row in assignments}
                ]
            )
            == 4
        )
        assert any(
            row["cycle_id"] == cycle_id and row["employee_id"] == "emp-c5"
            for row in rows["review_cycle_exceptions"]
        )
        assert any(
            row["logical_key"] == f"cycle:{cycle_id}:employee:emp-c1"
            for row in rows["notifications"]
        )
        headers = authenticate(http, "mira@example.test")
        assert any(row["id"] == cycle_id for row in http.get("/api/v1/review-cycles").json())
        assert (
            http.post(
                "/api/v1/review-cycles", headers=headers, json=payload(name="No permission")
            ).status_code
            == 403
        )
        headers = authenticate(http, "leo@example.test")
        assert all(row["id"] != cycle_id for row in http.get("/api/v1/review-cycles").json())


def test_manager_may_create_only_for_historical_assignee(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "priya@example.test")
        assert (
            http.post(
                "/api/v1/review-cycles", headers=headers, json=payload(employee_ids=["emp-c5"])
            ).status_code
            == 403
        )
        created = http.post(
            "/api/v1/review-cycles", headers=headers, json=payload(employee_ids=["emp-c1"])
        )
        assert created.status_code == 201, created.text
        assert created.json()["assignmentCount"] == 2
        assert http.get("/api/v1/review-templates").json()[0]["id"] == "tpl-1"


def test_scheduled_cycle_activation_respects_business_date_and_owner(tmp_path):
    runtime = tmp_path / "state.json"
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=runtime
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "priya@example.test")
        created = http.post(
            "/api/v1/review-cycles",
            headers=headers,
            json=payload(
                employee_ids=["emp-c1"],
                name="Scheduled review",
                submission_start="2026-12-04",
            ),
        )
        assert created.status_code == 201, created.text
        cycle_id = created.json()["cycle"]["id"]
        assert created.json()["cycle"]["state"] == "SCHEDULED"
        assert (
            http.post(f"/api/v1/review-cycles/{cycle_id}/activate", headers=headers).status_code
            == 409
        )
    later = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=runtime,
        demo_now="2026-12-04T09:00:00+05:30",
    )
    with TestClient(create_app(later)) as http:
        headers = authenticate(http, "mira@example.test")
        assert (
            http.post(f"/api/v1/review-cycles/{cycle_id}/activate", headers=headers).status_code
            == 403
        )
        headers = authenticate(http, "priya@example.test")
        activated = http.post(f"/api/v1/review-cycles/{cycle_id}/activate", headers=headers)
        assert activated.status_code == 200, activated.text
        assert activated.json()["state"] == "ACTIVE"


def test_uninvited_employee_can_have_review_assignment(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        created = http.post(
            "/api/v1/review-cycles",
            headers=headers,
            json=payload(name="Review before invitation", employee_ids=["emp-c4"]),
        )
        assert created.status_code == 201, created.text
        assert created.json()["assignmentCount"] == 1


def test_admin_resolves_missing_reviewer_with_explicit_project_scope(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        created = http.post(
            "/api/v1/review-cycles",
            headers=headers,
            json=payload(name="Jordan reviewer exception", employee_ids=["emp-c5"]),
        )
        assert created.status_code == 201, created.text
        cycle_id = created.json()["cycle"]["id"]
        exceptions = http.get(f"/api/v1/review-cycles/{cycle_id}/exceptions", headers=headers)
        assert exceptions.status_code == 200, exceptions.text
        exception_id = exceptions.json()[0]["id"]
        url = f"/api/v1/review-cycles/{cycle_id}/exceptions/{exception_id}/resolve"
        body = {
            "reviewer_id": "emp-m2",
            "project_ids": ["proj-manual"],
            "reason": "Approved reviewer override",
        }
        assert (
            http.post(url, headers=headers, json={**body, "project_ids": ["proj-gh"]}).status_code
            == 422
        )
        headers = authenticate(http, "priya@example.test")
        assert (
            http.get(f"/api/v1/review-cycles/{cycle_id}/exceptions", headers=headers).status_code
            == 403
        )
        assert http.post(url, headers=headers, json=body).status_code == 403
        headers = authenticate(http)
        resolved = http.post(url, headers=headers, json=body)
        assert resolved.status_code == 200, resolved.text
        assignment = resolved.json()["assignment"]
        assert assignment["reviewer_weight"] == 100
        assert assignment["scope_override"] is True
        assert resolved.json()["exception"]["state"] == "RESOLVED"
        assert http.post(url, headers=headers, json=body).status_code == 409
        rows = JsonStore(SEED, settings.runtime_file, settings.demo_password).snapshot()["tables"]
        assert [
            row["project_id"]
            for row in rows["review_assignment_projects"]
            if row["assignment_id"] == assignment["id"]
        ] == ["proj-manual"]
        assert (
            len([row for row in rows["review_forms"] if row["assignment_id"] == assignment["id"]])
            == 2
        )
        headers = authenticate(http, "daniel@example.test")
        assert any(
            row["id"] == assignment["id"]
            for row in http.get("/api/v1/reviews", headers=headers).json()
        )
