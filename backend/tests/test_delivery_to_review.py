from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def api(http, method, path, headers=None, **payload):
    response = http.request(
        method, f"/api/v1/{path}", headers=headers, json=payload if method != "GET" else None
    )
    assert response.is_success, f"{method} {path}: {response.status_code} {response.text}"
    return response.json()


def submit_review(http, headers, assignment_id, form_type, evidence_ids):
    detail = api(http, "GET", f"reviews/{assignment_id}")
    form = next(form for form in detail["forms"] if form["form_type"] == form_type)
    path = f"review-forms/{form['id']}"
    version = form["version"]
    for metric in detail["metrics"]:
        saved = api(
            http,
            "PUT",
            f"{path}/responses/{metric['id']}",
            headers,
            version=version,
            response_text="Assessed the handoff using the cycle rubric.",
            human_score=8,
            rationale="Human assessment",
            evidence_ids=evidence_ids if metric["metric_key"] == "delivery" else [],
        )
        version = saved["formVersion"]
    submitted = api(http, "POST", f"{path}/submit", headers, version=version)
    assert submitted["form"]["state"] == "SUBMITTED"


def test_manual_ticket_to_published_private_review(tmp_path):
    settings = Settings(
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        exports_dir=tmp_path / "exports",
        demo_password="synthetic-password-123",
        demo_now="2026-12-03T19:00:00+05:30",
    )
    project = "proj-manual"
    day = "2026-12-03"
    with TestClient(create_app(settings)) as http:
        manager = authenticate(http, "daniel@example.test")
        ticket = api(
            http, "POST", "tickets", manager, project_id=project, title="Prepare release handoff"
        )
        other = api(http, "POST", "tickets", manager, project_id=project, title="Plan next release")
        ticket_path = f"tickets/{ticket['id']}"
        assignment = api(
            http,
            "PUT",
            f"{ticket_path}/assignees",
            manager,
            version=ticket["version"],
            employee_ids=["emp-c1"],
        )
        sprint = api(
            http,
            "POST",
            "sprints",
            manager,
            project_id=project,
            name="Handoff sprint",
            start_date="2026-12-01",
            end_date=day,
            release_date=day,
        )
        sprint_path = f"sprints/{sprint['id']}"
        api(
            http,
            "POST",
            f"{sprint_path}/tickets",
            manager,
            ticket_id=ticket["id"],
            estimate_minutes=60,
        )
        api(http, "POST", f"{sprint_path}/start", manager)
        api(
            http,
            "POST",
            "jobs/run-now",
            manager,
            project_id=project,
            job_type="DAILY_CHECKIN",
            local_date=day,
        )

        employee = authenticate(http, "mira@example.test")
        worklog = api(
            http, "POST", "worklogs", employee, ticket_id=ticket["id"], work_date=day, minutes=45
        )
        assert worklog["sprint_id"] == sprint["id"]
        api(http, "PATCH", ticket_path, employee, version=assignment["version"], status="DONE")
        (draft,) = api(http, "GET", f"checkins?project_id={project}")
        assert ticket["id"] in draft["summary"]
        api(
            http,
            "POST",
            f"checkins/{draft['id']}/submit",
            employee,
            version=draft["version"],
            summary="Delivered the handoff",
            non_ticket_notes="Briefed support.",
        )
        retro = api(http, "POST", "retrospectives", employee, sprint_id=sprint["id"])
        retro_path = f"retrospectives/{retro['id']}"
        saved = api(
            http,
            "PUT",
            f"{retro_path}/responses/achievements",
            employee,
            version=retro["version"],
            response_text="The release handoff is documented.",
        )
        api(http, "POST", f"{retro_path}/submit", employee, version=saved["retroVersion"])

        manager = authenticate(http, "daniel@example.test")
        closed = api(http, "POST", f"{sprint_path}/close", manager)
        assert closed["facts"]["doneTickets"] == 1
        snapshots = api(http, "GET", f"{sprint_path}/snapshots")
        final = {s["unit"]: s for s in snapshots if s["freshness"] == "LOCAL_CLOSURE"}
        assert final["HOURS"]["burned_minutes"] == 45
        (outcome,) = final["TICKETS"]["ticket_outcomes"]
        assert (outcome["ticket_id"], outcome["outcome"]) == (ticket["id"], "COMPLETED")
        api(
            http,
            "POST",
            "jobs/run-now",
            manager,
            project_id=project,
            job_type="DAILY_REPORT",
            local_date=day,
        )
        (manager_report,) = api(http, "GET", f"reports?project_id={project}")
        assert other["id"] in manager_report["facts"]["openTicketIds"]
        team = api(http, "GET", f"{sprint_path}/team-retro")
        assert team["submittedEmployeeCount"] == 1
        assert team["outcomes"]["closedTickets"] == 1
        action = api(
            http,
            "POST",
            "retro-actions",
            manager,
            retro_id=retro["id"],
            title="Share the checklist",
            owner_employee_id="emp-c1",
            due_date="2026-12-07",
        )
        employee = authenticate(http, "mira@example.test")
        done = api(
            http,
            "PATCH",
            f"retro-actions/{action['id']}",
            employee,
            status="DONE",
            version=action["version"],
        )
        assert done["completed_at"]
        (personal_report,) = api(http, "GET", f"reports?project_id={project}")
        assert personal_report["facts"]["checkinState"] == "SUBMITTED"
        assert personal_report["facts"]["completedTodayIds"] == [ticket["id"]]
        assert other["id"] not in personal_report["facts"]["openTicketIds"]
        evidence = api(http, "GET", "evidence")
        work = next(
            e for e in evidence if e["type"] == "WORKLOG" and e["ticket_id"] == ticket["id"]
        )
        assert work["sprint_id"] == sprint["id"]

    # Open the submission window on the next business day against the same persisted runtime.
    review_settings = settings.model_copy(update={"demo_now": "2026-12-04T09:00:00+05:30"})
    with TestClient(create_app(review_settings)) as http:
        admin = authenticate(http)
        cycle = api(
            http,
            "POST",
            "review-cycles",
            admin,
            name="Handoff review",
            template_id="tpl-1",
            employee_ids=["emp-c1"],
            period_start=day,
            period_end=day,
            submission_start="2026-12-04",
            submission_deadline="2026-12-08",
            reviewer_deadline="2026-12-10",
            approval_deadline="2026-12-12",
            timezone="Asia/Kolkata",
        )["cycle"]
        employee = authenticate(http, "mira@example.test")
        assignments = {
            row["reviewer_id"]: row["id"]
            for row in api(http, "GET", "reviews")
            if row["cycle_id"] == cycle["id"]
        }
        assert assignments.keys() == {"emp-m1", "emp-m2"}
        for reviewer_id, assignment_id in assignments.items():
            links = [work["id"]] if reviewer_id == "emp-m2" else []
            submit_review(http, employee, assignment_id, "SELF", links)
        for reviewer_id, email in [
            ("emp-m2", "daniel@example.test"),
            ("emp-m1", "priya@example.test"),
        ]:
            reviewer = authenticate(http, email)
            assignment_id = assignments[reviewer_id]
            sources = api(http, "GET", f"reviews/{assignment_id}/evidence")
            can_see_work = reviewer_id == "emp-m2"
            assert (work["id"] in {e["id"] for e in sources}) == can_see_work
            submit_review(
                http, reviewer, assignment_id, "MANAGER", [work["id"]] if can_see_work else []
            )
        admin = authenticate(http)
        result = api(
            http,
            "POST",
            f"review-cycles/{cycle['id']}/results/emp-c1/approve",
            admin,
            final_score=8,
            rationale="Reviewed both submissions.",
        )
        assert result["consolidated_manager_score"] == 8
        api(http, "POST", f"reviews/results/{result['id']}/publish", admin)
        employee = authenticate(http, "mira@example.test")
        assert api(http, "GET", f"reviews/results/{result['id']}")["published_at"]
        export = api(http, "POST", "exports", employee, result_id=result["id"], format="xlsx")
        download = f"/api/v1/exports/{export['id']}/download"
        response = http.get(download)
        assert response.status_code == 200
        with BytesIO(response.content) as content:
            book = load_workbook(content, read_only=True)
            rows = list(book.active.values)
            book.close()
        assert ("Evidence reference", f"{work['id']} v{work['source_version']}") in rows
        authenticate(http, "leo@example.test")
        assert http.get(download).status_code == 404
