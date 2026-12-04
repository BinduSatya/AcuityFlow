import copy
import json

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_second_organisation_cannot_read_or_mutate_first_organisation_records(tmp_path):
    data = json.loads(SEED.read_text(encoding="utf-8"))
    tables = data["tables"]
    organisation = copy.deepcopy(tables["organisations"][0])
    organisation.update({"id": "org-isolated", "slug": "isolated", "name": "Isolated tenant"})
    tables["organisations"].append(organisation)
    user = copy.deepcopy(next(row for row in tables["users"] if row["id"] == "user-admin"))
    user.update({"id": "user-isolated", "email": "isolated@example.test"})
    tables["users"].append(user)
    employee = copy.deepcopy(next(row for row in tables["employees"] if row["id"] == "emp-admin"))
    employee.update(
        {
            "id": "emp-isolated",
            "organisation_id": "org-isolated",
            "corporate_email": "isolated@example.test",
            "display_name": "Isolated Admin",
        }
    )
    tables["employees"].append(employee)
    membership = copy.deepcopy(
        next(row for row in tables["memberships"] if row["employee_id"] == "emp-admin")
    )
    membership.update(
        {
            "id": "membership-isolated",
            "organisation_id": "org-isolated",
            "user_id": "user-isolated",
            "employee_id": "emp-isolated",
        }
    )
    tables["memberships"].append(membership)
    seed = tmp_path / "two-tenants.json"
    seed.write_text(json.dumps(data), encoding="utf-8")
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=seed, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "isolated@example.test")
        assert http.get("/api/v1/projects", headers=headers).json() == []
        assert http.get("/api/v1/tickets", headers=headers).json() == []
        assert http.get("/api/v1/reviews", headers=headers).json() == []
        assert http.get("/api/v1/reviews/results", headers=headers).json() == []
        assert http.get("/api/v1/review-cycles", headers=headers).json() == []
        assert http.post("/api/v1/jobs/run-due", headers=headers).json()["executed"] == []
        assert http.post("/api/v1/retention/run-now", headers=headers).json()["exports"] == 0
        assert http.post("/api/v1/integrations/conn-gh/sync", headers=headers).status_code == 404
        assert http.get("/api/v1/tickets/t-142", headers=headers).status_code == 404
        assert http.get("/api/v1/reviews/results/result-oct", headers=headers).status_code == 404
        assert (
            http.get("/api/v1/review-cycles/cycle-nov/exceptions", headers=headers).status_code
            == 404
        )
        assert (
            http.post(
                "/api/v1/reviews/results/result-oct/correct",
                headers=headers,
                json={"expected_version": 1, "final_score": 8, "reason": "Unauthorized correction"},
            ).status_code
            == 404
        )
        assert (
            http.post(
                "/api/v1/review-cycles/cycle-nov/exports",
                headers=headers,
                json={"format": "xlsx"},
            ).status_code
            == 404
        )
