import json

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def fill_form(http, headers, form_id, scores):
    version = 1
    for metric_id, score in scores.items():
        saved = http.put(
            f"/api/v1/review-forms/{form_id}/responses/{metric_id}",
            headers=headers,
            json={
                "version": version,
                "response_text": "Work and impact are described in linked evidence.",
                "human_score": score,
                "rationale": "Human assessment with examples",
            },
        )
        assert saved.status_code == 200, saved.text
        version = saved.json()["formVersion"]
    submitted = http.post(
        f"/api/v1/review-forms/{form_id}/submit", headers=headers, json={"version": version}
    )
    assert submitted.status_code == 200, submitted.text


def test_required_narrative_must_have_text_before_submission(tmp_path):
    seed = json.loads(SEED.read_text())
    metrics = seed["tables"]["review_metrics"]
    for key, required in [("reflection", True), ("notes", False)]:
        metrics.append(
            {
                **metrics[0],
                "id": key,
                "metric_key": key,
                "title": key.title(),
                "field_type": "TEXT",
                "max_score": None,
                "weight": 0,
                "required": required,
                "sort_order": len(metrics),
            }
        )
    seed_file = tmp_path / "review-seed.json"
    seed_file.write_text(json.dumps(seed))
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=seed_file,
        runtime_file=tmp_path / "state.json",
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "mira@example.test")
        form = "/api/v1/review-forms/as-nov-m2-self"
        version = 1
        for metric in ["metric-delivery", "metric-quality", "metric-learning"]:
            saved = http.put(
                f"{form}/responses/{metric}",
                headers=headers,
                json={"version": version, "response_text": "Reviewed my work.", "human_score": 8},
            )
            assert saved.status_code == 200, saved.text
            version = saved.json()["formVersion"]
        for response_text in ["   ", "I applied the review feedback to my next delivery."]:
            rejected = http.post(f"{form}/submit", headers=headers, json={"version": version})
            assert rejected.status_code == 422, rejected.text
            saved = http.put(
                f"{form}/responses/reflection",
                headers=headers,
                json={"version": version, "response_text": response_text},
            )
            assert saved.status_code == 200, saved.text
            version = saved.json()["formVersion"]
        accepted = http.post(f"{form}/submit", headers=headers, json={"version": version})
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["coveredWeight"] == "100"


def test_review_evidence_links_are_scoped_and_versioned(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "mira@example.test")
        detail = http.get("/api/v1/reviews/as-nov-m2").json()
        form = next(item for item in detail["forms"] if item["form_type"] == "SELF")
        endpoint = f"/api/v1/review-forms/{form['id']}/responses/metric-delivery"
        body = {"version": form["version"], "response_text": "Completed period work."}
        invalid = http.put(endpoint, headers=headers, json={**body, "evidence_ids": ["e-142"]})
        assert invalid.status_code == 404
        saved = http.put(endpoint, headers=headers, json={**body, "evidence_ids": ["e-manual"]})
        assert saved.status_code == 200, saved.text
        assert (
            http.put(endpoint, headers=headers, json={**body, "evidence_ids": []}).status_code
            == 409
        )
        current = http.get("/api/v1/reviews/as-nov-m2").json()["forms"][0]
        response = next(
            row for row in current["responses"] if row["metric_id"] == "metric-delivery"
        )
        assert response["evidence_ids"] == ["e-manual"]
        headers = authenticate(http, "priya@example.test")
        scoped = http.get("/api/v1/reviews/as-nov-m1").json()
        manager = next(item for item in scoped["forms"] if item["form_type"] == "MANAGER")
        denied = http.put(
            f"/api/v1/review-forms/{manager['id']}/responses/metric-delivery",
            headers=headers,
            json={**body, "version": manager["version"], "evidence_ids": ["e-manual"]},
        )
        assert denied.status_code == 404


def test_multi_reviewer_approval_and_period_evidence(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "mira@example.test")
        evidence = http.get("/api/v1/reviews/as-nov-m1/evidence").json()
        assert {item["id"] for item in evidence} == {"e-130", "e-manual", "e-retro"}
        draft = http.post(
            "/api/v1/reviews/as-nov-m1/field-draft?metric_id=metric-delivery", headers=headers
        )
        assert draft.status_code == 200, draft.text
        assert "e-142" not in draft.json()["draftText"]
        assert draft.json()["suggestedScore"] is None
        assert {row["id"] for row in draft.json()["citations"]} == {"e-130", "e-manual"}
        learning = http.post(
            "/api/v1/reviews/as-nov-m1/field-draft?metric_id=metric-learning", headers=headers
        )
        assert learning.status_code == 200, learning.text
        assert learning.json()["citations"] == [{"type": "evidence", "id": "e-retro"}]
        detail = http.get("/api/v1/reviews/as-nov-m2").json()
        assert all(form["form_type"] == "SELF" for form in detail["forms"])
        headers = authenticate(http, "daniel@example.test")
        assert all(
            form["form_type"] == "MANAGER"
            for form in http.get("/api/v1/reviews/as-nov-m2").json()["forms"]
        )
        headers = authenticate(http, "mira@example.test")
        fill_form(
            http,
            headers,
            "as-nov-m2-self",
            {"metric-delivery": 8, "metric-quality": 7, "metric-learning": 8},
        )

        headers = authenticate(http, "priya@example.test")
        manager_evidence = http.get("/api/v1/reviews/as-nov-m1/evidence").json()
        assert {item["id"] for item in manager_evidence} == {"e-130", "e-retro"}
        assert http.get("/api/v1/reviews/as-nov-m2").status_code == 404
        fill_form(
            http,
            headers,
            "as-nov-m1-manager",
            {"metric-delivery": 8, "metric-quality": 7, "metric-learning": 8},
        )

        headers = authenticate(http, "daniel@example.test")
        assert any(
            item["content_ref"] == "as-nov-m2-self"
            for item in http.get("/api/v1/notifications", headers=headers).json()
        )
        manager_evidence = http.get("/api/v1/reviews/as-nov-m2/evidence").json()
        assert {item["id"] for item in manager_evidence} == {"e-manual"}
        assert any(
            form["form_type"] == "SELF"
            for form in http.get("/api/v1/reviews/as-nov-m2").json()["forms"]
        )
        fill_form(
            http,
            headers,
            "as-nov-m2-manager",
            {"metric-delivery": 7, "metric-quality": 7, "metric-learning": 8},
        )

        headers = authenticate(http)
        assert any(
            item["content_ref"] == "as-nov-m2-manager"
            for item in http.get("/api/v1/notifications", headers=headers).json()
        )
        approved = http.post(
            "/api/v1/review-cycles/cycle-nov/results/emp-c1/approve",
            headers=headers,
            json={
                "final_score": 7.5,
                "rationale": "Reviewed both manager submissions and evidence",
            },
        )
        assert approved.status_code == 200, approved.text
        result = approved.json()
        assert result["consolidated_manager_score"] > 0
        assert result["final_score"] == 7.5
        published = http.post(f"/api/v1/reviews/results/{result['id']}/publish", headers=headers)
        assert published.status_code == 200, published.text
        assert published.json()["published_at"]
        assert (
            http.post(
                f"/api/v1/reviews/results/{result['id']}/publish", headers=headers
            ).status_code
            == 409
        )

        headers = authenticate(http, "mira@example.test")
        assert http.get(f"/api/v1/reviews/results/{result['id']}").status_code == 200
        assert any(
            item["content_ref"] == result["id"] for item in http.get("/api/v1/notifications").json()
        )
        assert (
            http.put(
                "/api/v1/review-forms/as-nov-m2-self/responses/metric-delivery",
                headers=headers,
                json={"version": 5, "response_text": "Change", "human_score": 10},
            ).status_code
            == 409
        )
