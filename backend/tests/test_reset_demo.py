import json
import sys
from pathlib import Path

from app.config import Settings
from app.store import JsonStore
from scripts import reset_demo

SEED = Path(__file__).resolve().parents[1] / "data/seed/acuityflow.json"


def test_reset_demo_backs_up_and_restores_seed(tmp_path, monkeypatch):
    seed = tmp_path / "data/seed/acuityflow.json"
    seed.parent.mkdir(parents=True)
    seed.write_bytes(SEED.read_bytes())
    runtime = tmp_path / "data/runtime/state.json"
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=seed,
        runtime_file=runtime,
    )
    store = JsonStore(seed, runtime, settings.demo_password)
    with store.transaction() as tables:
        tables["tickets"][0]["title"] = "Local edit before reset"
    monkeypatch.setattr(reset_demo, "Settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["reset_demo", "--confirm", "RESET_DEMO"])
    reset_demo.main()
    assert (
        json.loads(runtime.read_text())["tables"]["tickets"][0]["title"]
        != "Local edit before reset"
    )
    backups = list(runtime.parent.glob("state.backup.*.json"))
    assert len(backups) == 1
    assert (
        json.loads(backups[0].read_text())["tables"]["tickets"][0]["title"]
        == "Local edit before reset"
    )
    assert seed.read_bytes() == SEED.read_bytes()
