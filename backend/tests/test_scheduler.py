from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_due_jobs_run_once_for_workday(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        demo_now="2026-12-03T19:05:00+05:30",
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        first = http.post("/api/v1/jobs/run-due", headers=headers)
        assert first.status_code == 200, first.text
        assert first.json()["executed"]
        assert any(row["type"] == "DAILY_CHECKIN" for row in first.json()["executed"])
        assert any(row["type"] == "DAILY_REPORT" for row in first.json()["executed"])
        count = len(http.app.state.store.snapshot()["tables"]["job_runs"])
        second = http.post("/api/v1/jobs/run-due", headers=headers)
        assert second.status_code == 200, second.text
        assert all(row["deduplicated"] for row in second.json()["executed"])
        assert len(http.app.state.store.snapshot()["tables"]["job_runs"]) == count


def test_due_jobs_skip_nonworking_day(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        demo_now="2026-12-05T19:05:00+05:30",
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        result = http.post("/api/v1/jobs/run-due", headers=headers)
        assert result.status_code == 200
        assert result.json()["executed"] == []
