from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_versioned_run_now_snapshot_preserves_prior_facts(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "daniel@example.test")
        ticket = http.post(
            "/api/v1/tickets",
            headers=headers,
            json={"project_id": "proj-manual", "title": "Daily snapshot task"},
        ).json()
        sprint = http.post(
            "/api/v1/sprints",
            headers=headers,
            json={
                "project_id": "proj-manual",
                "name": "Snapshot sprint",
                "start_date": "2026-12-01",
                "end_date": "2026-12-05",
                "release_date": "2026-12-05",
            },
        ).json()
        url = f"/api/v1/sprints/{sprint['id']}"
        assert (
            http.post(
                f"{url}/tickets",
                headers=headers,
                json={"ticket_id": ticket["id"], "estimate_minutes": 360},
            ).status_code
            == 201
        )
        assert (
            http.put(
                f"{url}/capacity",
                headers=headers,
                json={"employee_id": "emp-c1", "bandwidth_pct": 50},
            ).status_code
            == 200
        )
        assert http.post(f"{url}/start", headers=headers).status_code == 200
        first = http.post(f"{url}/snapshots/run-now", headers=headers)
        assert first.status_code == 200, first.text
        assert first.json()["created"] == 2
        assert http.post(f"{url}/snapshots/run-now", headers=headers).json()["created"] == 0
        ticket_snapshot = next(row for row in first.json()["snapshots"] if row["unit"] == "TICKETS")
        assert ticket_snapshot["remaining"] == 1
        changed = http.patch(
            f"/api/v1/tickets/{ticket['id']}",
            headers=headers,
            json={"version": 1, "status": "DONE"},
        )
        assert changed.status_code == 200, changed.text
        second = http.post(f"{url}/snapshots/run-now", headers=headers)
        assert second.status_code == 200, second.text
        assert second.json()["created"] == 2
        assert (
            next(row for row in second.json()["snapshots"] if row["unit"] == "TICKETS")["remaining"]
            == 0
        )
        stored = http.get(f"{url}/snapshots").json()
        assert any(row["id"] == ticket_snapshot["id"] and row["remaining"] == 1 for row in stored)
        chart = http.get(f"{url}/burndown?unit=TICKETS")
        assert chart.status_code == 200, chart.text
        assert chart.json()["numericUnit"] == "TICKETS"
        assert chart.json()["points"][-1]["actualRemaining"] == 0
        assert chart.json()["points"][-1]["sourceEventIds"]
        assert chart.json()["forecast"] is None
        headers = authenticate(http, "mira@example.test")
        assert http.post(f"{url}/snapshots/run-now", headers=headers).status_code == 404
        assert http.get(f"{url}/burndown?unit=TICKETS").status_code == 200


def test_closure_snapshot_is_latest_version_for_its_day(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "daniel@example.test")
        sprint = http.post(
            "/api/v1/sprints",
            headers=headers,
            json={
                "project_id": "proj-manual",
                "name": "Closed chart sprint",
                "start_date": "2026-12-01",
                "end_date": "2026-12-02",
                "release_date": "2026-12-02",
            },
        ).json()
        url = f"/api/v1/sprints/{sprint['id']}"
        assert http.post(f"{url}/start", headers=headers).status_code == 200
        assert http.post(f"{url}/snapshots/run-now", headers=headers).status_code == 200
        closed = http.post(f"{url}/close", headers=headers, json={"exception_reason": None})
        assert closed.status_code == 200, closed.text
        point = http.get(f"{url}/burndown?unit=TICKETS").json()["points"][-1]
        assert point["freshness"] == "LOCAL_CLOSURE"
        assert point["version"] == 3
