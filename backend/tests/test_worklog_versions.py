from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_worklog_edit_creates_active_revision_and_preserves_history(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        admin = authenticate(http)
        sprint = http.post(
            "/api/v1/sprints",
            headers=admin,
            json={
                "project_id": "proj-manual",
                "name": "Worklog revisions",
                "start_date": "2026-11-30",
                "end_date": "2026-12-02",
                "release_date": "2026-12-02",
            },
        )
        assert sprint.status_code == 201, sprint.text
        sprint_id = sprint.json()["id"]
        ticket = http.post(
            "/api/v1/tickets",
            headers=admin,
            json={"project_id": "proj-manual", "title": "Review deployment PR"},
        )
        assert ticket.status_code == 201, ticket.text
        ticket_id = ticket.json()["id"]
        tables = http.app.state.store.snapshot()["tables"]
        assert any(
            row["ticket_id"] == ticket_id and row["event_type"] == "TICKET_CREATED"
            for row in tables["ticket_events"]
        )
        assert any(
            row["entity_id"] == ticket_id and row["action"] == "TICKET_CREATED"
            for row in tables["audit_events"]
        )
        assigned = http.put(
            f"/api/v1/tickets/{ticket_id}/assignees",
            headers=admin,
            json={"version": 1, "employee_ids": ["emp-c1"]},
        )
        assert assigned.status_code == 200, assigned.text
        committed = http.post(
            f"/api/v1/sprints/{sprint_id}/tickets",
            headers=admin,
            json={"ticket_id": ticket_id, "estimate_minutes": 120},
        )
        assert committed.status_code == 201, committed.text
        assert http.post(f"/api/v1/sprints/{sprint_id}/start", headers=admin).status_code == 200

        contributor = authenticate(http, "mira@example.test")
        created = http.post(
            "/api/v1/worklogs",
            headers=contributor,
            json={
                "ticket_id": ticket_id,
                "work_date": "2026-12-02",
                "minutes": 60,
                "kind": "WORK",
                "note": "Implemented the ticket changes",
            },
        )
        assert created.status_code == 201, created.text
        old_id = created.json()["id"]
        revised = http.patch(
            f"/api/v1/worklogs/{old_id}",
            headers=contributor,
            json={"version": 1, "minutes": 90, "kind": "PR", "note": "Updated PR effort"},
        )
        assert revised.status_code == 200, revised.text
        current = revised.json()
        assert current["id"] != old_id
        assert current["supersedes_id"] == old_id
        assert current["version"] == 2
        assert current["minutes"] == 90
        assert current["kind"] == "PR"
        history = http.get(f"/api/v1/worklogs/{old_id}/history", headers=contributor)
        assert history.status_code == 200, history.text
        assert [row["version"] for row in history.json()] == [1, 2]

        stale = http.patch(
            f"/api/v1/worklogs/{old_id}",
            headers=contributor,
            json={"version": 1, "minutes": 75},
        )
        assert stale.status_code == 409
        listed = http.get("/api/v1/worklogs", headers=contributor, params={"ticket_id": ticket_id})
        assert listed.status_code == 200, listed.text
        assert [row["id"] for row in listed.json()] == [current["id"]]
        assert (
            http.get(f"/api/v1/sprints/{sprint_id}", headers=contributor).json()["facts"][
                "burnedMinutes"
            ]
            == 90
        )

        tables = http.app.state.store.snapshot()["tables"]
        history = [row for row in tables["worklogs"] if row["ticket_id"] == ticket_id]
        assert len(history) == 2
        assert any(row["action"] == "WORKLOG_UPDATED" for row in tables["audit_events"])
