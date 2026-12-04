from datetime import datetime
from pathlib import Path

import pytest

from app.services import find
from app.sprint_service import close_sprint, reopen_sprint, sprint_rows
from app.sprint_snapshots_service import capture_snapshot
from app.store import JsonStore

ADMIN = {"organisationId": "org-demo", "employeeId": "emp-admin", "role": "ADMIN"}
AT_END = datetime.fromisoformat("2026-12-11T18:00:00+05:30")
SEED = Path(__file__).resolve().parents[1] / "data" / "seed" / "acuityflow.json"


@pytest.fixture
def store(tmp_path):
    return JsonStore(SEED, tmp_path / "state.json", "synthetic-password-123")


def final_snapshots(store, version):
    return {
        row["unit"]: row
        for row in store.snapshot()["tables"]["sprint_daily_snapshots"]
        if row["sprint_id"] == "sprint-04" and row.get("closure_version") == version
    }


def test_held_and_dropped_tickets_close_without_a_spillover_exception(store):
    with store.transaction() as tables:
        for _, _, ticket in sprint_rows(tables, "sprint-04"):
            ticket["canonical_status"] = "DONE"
        find(tables["tickets"], "t-156")["canonical_status"] = "DROPPED"
        find(tables["tickets"], "t-168")["canonical_status"] = "HOLD"

    closed = close_sprint(store, ADMIN, "sprint-04", AT_END, None)
    assert closed["unresolvedTicketIds"] == []
    assert closed["facts"]["state"] == "CLOSED"
    assert closed["facts"]["remainingMinutes"] == 0
    tickets = final_snapshots(store, 1)["TICKETS"]
    assert tickets["remaining"] == 0
    outcomes = {r["ticket_id"]: r for r in tickets["ticket_outcomes"]}
    assert outcomes["t-156"]["outcome"] == "DROPPED"
    assert outcomes["t-168"]["outcome"] == "HOLD"
    assert all(row["spillover_reason"] is None for row in outcomes.values())


def test_closure_captures_actual_capacity_and_scope_for_both_units(store):
    with store.transaction() as tables:
        removed = find(tables["sprint_tickets"], "st-171-04")
        removed["removed_at"] = AT_END.isoformat()

    daily = capture_snapshot(store, ADMIN, "sprint-04", AT_END)["snapshots"]
    close_sprint(store, ADMIN, "sprint-04", AT_END, "Pending dependency")
    closed = final_snapshots(store, 1)
    for before in daily:
        final = closed[before["unit"]]
        assert final["capacity_minutes"] == before["capacity_minutes"] > 0
        assert final["scope_added"] == before["scope_added"]
        assert final["scope_removed"] == before["scope_removed"]
    assert (closed["TICKETS"]["scope_added"], closed["TICKETS"]["scope_removed"]) == (1, 1)
    assert (closed["HOURS"]["scope_added"], closed["HOURS"]["scope_removed"]) == (240, 360)


def test_reclosing_creates_an_independent_ticket_outcome_history(store):
    closed = close_sprint(store, ADMIN, "sprint-04", AT_END, "Pending dependency")
    original = final_snapshots(store, 1)["TICKETS"]
    reopened = reopen_sprint(
        store, ADMIN, "sprint-04", closed["sprint"]["version"], "Correct ticket outcome", AT_END
    )
    assert reopened["state"] == "ACTIVE"
    with store.transaction() as tables:
        member = find(tables["sprint_tickets"], "st-156-04")
        assert member["outcome"] == "SPILLOVER"
        assert member["spillover_reason"] == "Pending dependency"
        find(tables["tickets"], "t-156")["canonical_status"] = "DONE"

    close_sprint(store, ADMIN, "sprint-04", AT_END, "Updated dependencies")
    assert final_snapshots(store, 1)["TICKETS"] == original
    corrected = final_snapshots(store, 2)["TICKETS"]
    first = next(row for row in original["ticket_outcomes"] if row["ticket_id"] == "t-156")
    second = next(row for row in corrected["ticket_outcomes"] if row["ticket_id"] == "t-156")
    assert (first["outcome"], first["spillover_reason"]) == ("SPILLOVER", "Pending dependency")
    assert (second["outcome"], second["spillover_reason"]) == ("COMPLETED", None)


def test_reopening_a_legacy_sprint_archives_the_original_ticket_decisions(store):
    sprint = find(store.snapshot()["tables"]["sprints"], "sprint-03")
    reopen_sprint(store, ADMIN, sprint["id"], sprint["version"], "Review previous sprint", AT_END)
    audit = store.snapshot()["tables"]["audit_events"][-1]
    assert audit["action"] == "SPRINT_REOPENED"
    assert audit["before"]["closure_version"] == sprint["closure_version"]
    outcomes = {r["ticket_id"]: r["outcome"] for r in audit["before"]["ticket_outcomes"]}
    assert outcomes == {"t-130": "COMPLETED", "t-131": "COMPLETED", "t-174": "SPILLOVER"}
