from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate
from tests.test_review_cycles_create import payload as cycle_payload


def template_payload(metrics, **changes):
    return {
        "name": "Growth rubric v2",
        "target_role": "CONTRIBUTOR",
        "target_employee_id": "emp-c1",
        "parent_template_id": "tpl-1",
        "metrics": [
            {
                key: value
                for key, value in row.items()
                if key not in {"id", "organisation_id", "template_id"}
            }
            for row in metrics
        ],
        **changes,
    }


def test_manager_template_preserves_locked_fields_and_can_feed_cycle(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "priya@example.test")
        original = http.get("/api/v1/review-templates/tpl-1").json()["metrics"]
        altered = template_payload(original)
        altered["metrics"][0]["weight"] = 50
        assert (
            http.post("/api/v1/review-templates", headers=headers, json=altered).status_code == 422
        )
        custom = template_payload(original)
        custom["metrics"][1]["rubric"] = "Assess collaboration with linked examples."
        created = http.post("/api/v1/review-templates", headers=headers, json=custom)
        assert created.status_code == 201, created.text
        template_id = created.json()["template"]["id"]
        assert created.json()["template"]["version"] == 2
        assert http.get(f"/api/v1/review-templates/{template_id}").status_code == 200
        cycle = http.post(
            "/api/v1/review-cycles",
            headers=headers,
            json=cycle_payload(
                name="Custom rubric cycle", employee_ids=["emp-c1"], template_id=template_id
            ),
        )
        assert cycle.status_code == 201, cycle.text
        assignment = next(
            row
            for row in http.get("/api/v1/reviews").json()
            if row["cycle_id"] == cycle.json()["cycle"]["id"]
        )
        assert assignment["effective_template_id"] == template_id
        assert (
            http.post(
                "/api/v1/review-templates",
                headers=headers,
                json=template_payload(original, name="Not assigned", target_employee_id="emp-c5"),
            ).status_code
            == 403
        )


def test_contributor_cannot_publish_template(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "mira@example.test")
        metrics = http.get("/api/v1/review-templates/tpl-1").json()["metrics"]
        assert (
            http.post(
                "/api/v1/review-templates", headers=headers, json=template_payload(metrics)
            ).status_code
            == 403
        )
