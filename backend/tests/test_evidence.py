from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_my_work_period_and_historical_manager_scope(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        authenticate(http, "mira@example.test")
        november = http.get("/api/v1/evidence?start_date=2026-11-01&end_date=2026-11-30").json()
        assert {row["id"] for row in november} == {"e-130", "e-manual", "e-retro"}
        historical = next(row for row in november if row["id"] == "e-130")
        assert historical["ticket_title"] == "November API validation"
        assert {manager["id"] for manager in historical["managers"]} == {"emp-m1"}
        assert historical["assigned_by"]
        authenticate(http, "priya@example.test")
        manager = http.get(
            "/api/v1/evidence?employee_id=emp-c1&start_date=2026-11-01&end_date=2026-11-30"
        ).json()
        assert {row["id"] for row in manager} == {"e-130", "e-retro"}
        authenticate(http, "daniel@example.test")
        manager = http.get(
            "/api/v1/evidence?employee_id=emp-c1&start_date=2026-11-01&end_date=2026-11-30"
        ).json()
        assert {row["id"] for row in manager} == {"e-manual"}
        authenticate(http, "leo@example.test")
        assert http.get("/api/v1/evidence?employee_id=emp-c1").status_code == 404
