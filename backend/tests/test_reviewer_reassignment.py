from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import JsonStore
from tests.test_core import SEED, authenticate
from tests.test_review_cycles_create import payload
from tests.test_reviews import fill_form


def test_admin_reassigns_reviewer_without_erasing_prior_forms(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        cycle = http.post(
            "/api/v1/review-cycles",
            headers=headers,
            json=payload(name="Leo reviewer change", employee_ids=["emp-c2"]),
        )
        assert cycle.status_code == 201, cycle.text
        cycle_id = cycle.json()["cycle"]["id"]
        old_assignment = next(
            row for row in http.get("/api/v1/reviews").json() if row["cycle_id"] == cycle_id
        )
        old_detail = http.get(f"/api/v1/reviews/{old_assignment['id']}").json()
        old_manager_form = next(
            form for form in old_detail["forms"] if form["form_type"] == "MANAGER"
        )
        headers = authenticate(http, "priya@example.test")
        denied = http.post(
            f"/api/v1/reviews/{old_assignment['id']}/reassign",
            headers=headers,
            json={"reviewer_id": "emp-m2", "reason": "Reviewer unavailable"},
        )
        assert denied.status_code == 403
        headers = authenticate(http)
        replaced = http.post(
            f"/api/v1/reviews/{old_assignment['id']}/reassign",
            headers=headers,
            json={"reviewer_id": "emp-m2", "reason": "Reviewer unavailable"},
        )
        assert replaced.status_code == 200, replaced.text
        new_assignment = replaced.json()["assignment"]
        assert new_assignment["reviewer_weight"] == old_assignment["reviewer_weight"]
        assert new_assignment["scope_override"] is True
        assert (
            http.post(
                f"/api/v1/reviews/{old_assignment['id']}/reassign",
                headers=headers,
                json={"reviewer_id": "emp-m2", "reason": "Repeat request"},
            ).status_code
            == 409
        )
        rows = JsonStore(SEED, settings.runtime_file, settings.demo_password).snapshot()["tables"]
        assert (
            next(row for row in rows["review_assignments"] if row["id"] == old_assignment["id"])[
                "state"
            ]
            == "REPLACED"
        )
        assert (
            len(
                [
                    row
                    for row in rows["review_forms"]
                    if row["assignment_id"] == old_assignment["id"]
                ]
            )
            == 2
        )
        assert (
            len(
                [
                    row
                    for row in rows["review_forms"]
                    if row["assignment_id"] == new_assignment["id"]
                ]
            )
            == 2
        )
        assert any(
            row["assignment_id"] == new_assignment["id"] and row["project_id"] == "proj-gh"
            for row in rows["review_assignment_projects"]
        )
        headers = authenticate(http, "priya@example.test")
        assert (
            http.put(
                f"/api/v1/review-forms/{old_manager_form['id']}/responses/metric-delivery",
                headers=headers,
                json={"version": 1, "response_text": "Old reviewer edit", "human_score": 8},
            ).status_code
            == 409
        )
        headers = authenticate(http, "daniel@example.test")
        assert any(row["id"] == new_assignment["id"] for row in http.get("/api/v1/reviews").json())
        assert any(
            row["content_ref"] == new_assignment["id"]
            for row in http.get("/api/v1/notifications").json()
        )
        headers = authenticate(http)
        new_forms = http.get(f"/api/v1/reviews/{new_assignment['id']}").json()["forms"]
        self_form = next(row for row in new_forms if row["form_type"] == "SELF")
        manager_form = next(row for row in new_forms if row["form_type"] == "MANAGER")
        scores = {"metric-delivery": 8, "metric-quality": 7, "metric-learning": 8}
        headers = authenticate(http, "leo@example.test")
        fill_form(http, headers, self_form["id"], scores)
        headers = authenticate(http, "daniel@example.test")
        fill_form(http, headers, manager_form["id"], scores)
        headers = authenticate(http)
        approved = http.post(
            f"/api/v1/review-cycles/{cycle_id}/results/emp-c2/approve",
            headers=headers,
            json={"final_score": 7.5, "rationale": "Reviewed the replacement manager's assessment"},
        )
        assert approved.status_code == 200, approved.text
        assert set(approved.json()["weights_snapshot"]) == {new_assignment["id"]}
        result_id = approved.json()["id"]
        published = http.post(f"/api/v1/reviews/results/{result_id}/publish", headers=headers)
        assert published.status_code == 200, published.text
        rows = JsonStore(SEED, settings.runtime_file, settings.demo_password).snapshot()["tables"]
        assert (
            next(row for row in rows["review_assignments"] if row["id"] == old_assignment["id"])[
                "state"
            ]
            == "REPLACED"
        )
        headers = authenticate(http, "priya@example.test")
        assert all(
            row["id"] != result_id
            for row in http.get("/api/v1/reviews/results", headers=headers).json()
        )
        assert http.get(f"/api/v1/reviews/results/{result_id}", headers=headers).status_code == 404
