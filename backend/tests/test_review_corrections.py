from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import JsonStore
from tests.test_core import SEED, authenticate


def test_admin_correction_versions_published_result_and_notifies_employee(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
    )
    with TestClient(create_app(settings)) as http:
        url = "/api/v1/reviews/results/result-oct"
        payload = {
            "expected_version": 1,
            "final_score": 8.2,
            "reason": "Corrected documented scoring error",
        }
        headers = authenticate(http, "priya@example.test")
        assert http.post(f"{url}/correct", headers=headers, json=payload).status_code == 403
        headers = authenticate(http)
        assert (
            http.post(
                f"{url}/correct", headers=headers, json={**payload, "final_score": 11}
            ).status_code
            == 422
        )
        corrected = http.post(f"{url}/correct", headers=headers, json=payload)
        assert corrected.status_code == 201, corrected.text
        result = corrected.json()
        assert result["result_version"] == 2
        assert result["supersedes_id"] == "result-oct"
        assert result["final_score"] == 8.2
        assert result["correction_reason"] == payload["reason"]
        assert http.post(f"{url}/correct", headers=headers, json=payload).status_code == 409
        rows = JsonStore(SEED, settings.runtime_file, settings.demo_password).snapshot()["tables"]
        original = next(row for row in rows["review_results"] if row["id"] == "result-oct")
        assert original["result_version"] == 1
        assert original["final_score"] == 7.7
        assert original["published_at"] == "2026-11-09T10:00:00+05:30"
        assert any(
            row["action"] == "REVIEW_RESULT_CORRECTED" and row["entity_id"] == result["id"]
            for row in rows["audit_events"]
        )
        headers = authenticate(http, "mira@example.test")
        latest = http.get("/api/v1/reviews/results", headers=headers)
        assert latest.status_code == 200, latest.text
        assert [row["id"] for row in latest.json() if row["cycle_id"] == "cycle-oct"] == [
            result["id"]
        ]
        history = http.get(f"{url}/history", headers=headers)
        assert history.status_code == 200, history.text
        assert [row["result_version"] for row in history.json()] == [1, 2]
        assert any(
            row["content_ref"] == result["id"]
            for row in http.get("/api/v1/notifications", headers=headers).json()
        )
        headers = authenticate(http, "leo@example.test")
        assert http.get(f"{url}/history", headers=headers).status_code == 404


def test_admin_returns_submitted_form_with_snapshot_and_reason(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
    )
    with TestClient(create_app(settings)) as http:
        url = "/api/v1/review-forms/as-nov-m1-self"
        payload = {"expected_version": 1, "reason": "Please clarify the quality impact"}
        headers = authenticate(http, "priya@example.test")
        assert http.post(f"{url}/return", headers=headers, json=payload).status_code == 403
        headers = authenticate(http)
        returned = http.post(f"{url}/return", headers=headers, json=payload)
        assert returned.status_code == 200, returned.text
        assert returned.json()["state"] == "DRAFT"
        assert returned.json()["version"] == 2
        assert returned.json()["revision_history"][0]["reason"] == payload["reason"]
        assert http.post(f"{url}/return", headers=headers, json=payload).status_code == 409
        headers = authenticate(http, "mira@example.test")
        assert any(
            row["content_ref"] == "as-nov-m1-self"
            for row in http.get("/api/v1/notifications", headers=headers).json()
        )
        edited = http.put(
            f"{url}/responses/metric-delivery",
            headers=headers,
            json={
                "version": 2,
                "response_text": "Clarified evidence and outcome",
                "human_score": 8,
            },
        )
        assert edited.status_code == 200, edited.text
        submitted = http.post(f"{url}/submit", headers=headers, json={"version": 3})
        assert submitted.status_code == 200, submitted.text
        rows = JsonStore(SEED, settings.runtime_file, settings.demo_password).snapshot()["tables"]
        form = next(row for row in rows["review_forms"] if row["id"] == "as-nov-m1-self")
        assert form["state"] == "SUBMITTED"
        assert (
            form["revision_history"][0]["responses"][0]["response_text"]
            != "Clarified evidence and outcome"
        )
        assert any(row["action"] == "REVIEW_FORM_RETURNED" for row in rows["audit_events"])
