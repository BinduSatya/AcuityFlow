from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_local_jobs_deduplicate_and_scope_reports(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "priya@example.test")
        report_request = {
            "project_id": "proj-gh",
            "job_type": "DAILY_REPORT",
            "local_date": "2026-12-03",
        }
        assert (
            http.post("/api/v1/jobs/run-now", headers=headers, json=report_request).status_code
            == 409
        )
        checkin_request = {**report_request, "job_type": "DAILY_CHECKIN"}
        first = http.post("/api/v1/jobs/run-now", headers=headers, json=checkin_request)
        assert first.status_code == 200, first.text
        again = http.post("/api/v1/jobs/run-now", headers=headers, json=checkin_request)
        assert again.json()["deduplicated"] is True
        assert again.json()["id"] == first.json()["id"]
        report_run = http.post("/api/v1/jobs/run-now", headers=headers, json=report_request)
        assert report_run.status_code == 200, report_run.text
        assert report_run.json()["created"] > 0
        headers = authenticate(http, "mira@example.test")
        reports = http.get("/api/v1/reports?project_id=proj-gh").json()
        assert len(reports) == 1
        assert reports[0]["recipient_id"] == "emp-c1"
        assert reports[0]["facts"]["checkinState"] == "SUBMITTED"
        notifications = http.get("/api/v1/notifications").json()
        assert all(item["recipient_id"] == "emp-c1" for item in notifications)
        assert http.get(f"/api/v1/jobs/{report_run.json()['id']}").status_code == 404


def test_checkin_submit_preserves_prior_draft(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "leo@example.test")
        checkins = http.get("/api/v1/checkins?project_id=proj-gh").json()
        if not checkins:
            headers = authenticate(http, "priya@example.test")
            http.post(
                "/api/v1/jobs/run-now",
                headers=headers,
                json={
                    "project_id": "proj-gh",
                    "job_type": "DAILY_CHECKIN",
                    "local_date": "2026-12-03",
                },
            )
            headers = authenticate(http, "leo@example.test")
            checkins = http.get("/api/v1/checkins?project_id=proj-gh").json()
        checkin = next(row for row in checkins if row["state"] == "DRAFT")
        other_headers = authenticate(http, "mira@example.test")
        denied = http.post(
            f"/api/v1/checkins/{checkin['id']}/submit",
            headers=other_headers,
            json={"version": checkin["version"], "summary": "Someone else's check-in"},
        )
        assert denied.status_code == 404
        headers = authenticate(http, "leo@example.test")
        submitted = http.post(
            f"/api/v1/checkins/{checkin['id']}/submit",
            headers=headers,
            json={
                "version": checkin["version"],
                "summary": "Worked on the validation fix",
                "non_ticket_notes": "Helped with review",
                "tomorrow_plan": "Run tests",
            },
        )
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["state"] == "SUBMITTED"
        assert (
            http.post(
                f"/api/v1/checkins/{checkin['id']}/submit",
                headers=headers,
                json={"version": checkin["version"], "summary": "Overwrite"},
            ).status_code
            == 409
        )
        assert any(
            row["checkin_id"] == checkin["id"]
            for row in http.app.state.store.snapshot()["tables"]["checkin_versions"]
        )


def test_manager_contributing_to_another_project_gets_a_personal_report(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "daniel@example.test")
        base = {"project_id": "proj-manual"}
        tickets = []
        for title in ["Priya's assigned work", "Other open work"]:
            created = http.post("/api/v1/tickets", headers=headers, json={**base, "title": title})
            assert created.status_code == 201, created.text
            tickets.append(created.json()["id"])
        assigned = http.put(
            f"/api/v1/tickets/{tickets[0]}/assignees",
            headers=headers,
            json={"version": 1, "employee_ids": ["emp-m1"]},
        )
        assert assigned.status_code == 200, assigned.text
        for kind in ["DAILY_CHECKIN", "DAILY_REPORT"]:
            run = http.post(
                "/api/v1/jobs/run-now",
                headers=headers,
                json={**base, "job_type": kind, "local_date": "2026-12-03"},
            )
            assert run.status_code == 200, run.text
        for email, role in [
            ("daniel@example.test", "MANAGER"),
            ("admin@example.test", "ADMIN"),
            ("priya@example.test", "CONTRIBUTOR"),
        ]:
            authenticate(http, email)
            (report,) = http.get("/api/v1/reports", params=base).json()
            assert report["role"] == role
            open_tickets = report["facts"]["openTicketIds"]
            assert tickets[0] in open_tickets
            assert (tickets[1] in open_tickets) == (role != "CONTRIBUTOR")


def test_late_checkin_creates_report_revision(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "priya@example.test")
        base = {"project_id": "proj-gh", "local_date": "2026-12-03"}
        http.post(
            "/api/v1/jobs/run-now", headers=headers, json={**base, "job_type": "DAILY_CHECKIN"}
        )
        first = http.post(
            "/api/v1/jobs/run-now", headers=headers, json={**base, "job_type": "DAILY_REPORT"}
        )
        assert first.status_code == 200, first.text
        headers = authenticate(http, "leo@example.test")
        draft = next(
            row
            for row in http.get("/api/v1/checkins?project_id=proj-gh").json()
            if row["state"] == "DRAFT"
        )
        http.post(
            f"/api/v1/checkins/{draft['id']}/submit",
            headers=headers,
            json={"version": draft["version"], "summary": "Completed validation work"},
        )
        headers = authenticate(http, "priya@example.test")
        revised = http.post(
            "/api/v1/jobs/run-now", headers=headers, json={**base, "job_type": "DAILY_REPORT"}
        )
        assert revised.status_code == 200, revised.text
        assert revised.json()["deduplicated"] is False
        headers = authenticate(http, "leo@example.test")
        reports = http.get("/api/v1/reports?project_id=proj-gh").json()
        assert [report["version"] for report in reports] == [1, 2]
        assert reports[-1]["facts"]["checkinState"] == "SUBMITTED"


def test_daily_job_emails_send_once_and_use_recipient_scope(tmp_path, monkeypatch):
    settings = Settings(
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        demo_password="synthetic-password-123",
        clock_mode="fixed",
        google_app_password="mocked-password",
    )
    sent = []
    monkeypatch.setattr(
        "app.legacy_daily_delivery.send_mail", lambda settings, **mail: sent.append(mail)
    )

    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "daniel@example.test")
        base = {"project_id": "proj-manual"}
        for title in ["Private assigned ticket", "Unassigned ticket"]:
            created = http.post("/api/v1/tickets", headers=headers, json={**base, "title": title})
            assert created.status_code == 201, created.text
            if title == "Private assigned ticket":
                assigned = http.put(
                    f"/api/v1/tickets/{created.json()['id']}/assignees",
                    headers=headers,
                    json={"version": 1, "employee_ids": ["emp-m1"]},
                )
                assert assigned.status_code == 200, assigned.text
        for kind in ["DAILY_CHECKIN", "DAILY_REPORT"]:
            payload = {**base, "job_type": kind, "local_date": "2026-12-03"}
            result = http.post("/api/v1/jobs/run-now", headers=headers, json=payload)
            assert result.status_code == 200, result.text
            second = http.post("/api/v1/jobs/run-now", headers=headers, json=payload)
            assert second.json()["deduplicated"] is True

    for_recipient = [item for item in sent if item["recipient"] == "priya@example.test"]
    assert {item["subject"].split(" · ")[0] for item in for_recipient} == {
        "Daily check-in",
        "Daily report",
        "Your incomplete tickets",
    }
    assert len(for_recipient) == 3
    report = next(item for item in for_recipient if item["subject"].startswith("Daily report"))
    assert "Your assigned tickets" in report["text_body"]
    incomplete = next(item for item in for_recipient if "incomplete" in item["subject"])
    assert "Private assigned ticket" in incomplete["text_body"]
    assert "Unassigned ticket" not in incomplete["text_body"]
