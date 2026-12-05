import json
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.relational_sprint_operations import visible_tickets
from app.retro_suggestions import suggest
from app.sprint_delivery import deliver_notification, routes
from app.sprint_github_effort import parse_hours
from app.sprint_progress import answer_question, describe, member_summaries, render_summary
from app.sprint_sheet import (
    available_minutes,
    calendar_defaults,
    category_summary,
    ideal_series,
    member_rows,
    sheet_config,
    sheet_status,
    ticket_category,
    ticket_rows,
)


def test_github_title_keeps_estimate_and_burned_hours_per_assignee():
    maya = {"id": 501, "login": "maya-dev"}
    renu = {"id": 502, "login": "renu-dev"}
    multiple = parse_hours(
        "Implement webhook validation ST 05/05 HRS 12/10 (Maya) 06/08 (Renu)", [maya, renu]
    )
    assert [(v["github_id"], v["burned_minutes"], v["estimated_minutes"]) for v in multiple] == [
        (501, 720, 600),
        (502, 360, 480),
    ]
    logins = parse_hours(
        "Implement webhook validation ST 05/05 HRS 10/10 (maya-dev) 08/08 (renu-dev)", [maya, renu]
    )
    assert [(v["github_id"], v["burned_minutes"]) for v in logins] == [(501, 600), (502, 480)]
    single = parse_hours("Implement basehook validation ST 02/02 HRS 06/08", [maya])
    assert [(v["github_id"], v["burned_minutes"], v["estimated_minutes"]) for v in single] == [
        (501, 360, 480)
    ]
    assert parse_hours("Implement validation HRS 06/08", [maya, renu])[0]["github_id"] is None
    assert parse_hours("ST 02/02 only", [maya]) == []


def test_employee_ticket_facts_exclude_other_assignees_and_unauthorized_items():
    maya, renu = uuid4(), uuid4()
    records = [
        {
            "assignee_ids": [maya, renu],
            "actual_by_user": {str(maya): 720, str(renu): 360},
            "github_effort": [
                {
                    "user_id": maya,
                    "login": "maya-dev",
                    "burned_minutes": 720,
                    "estimated_minutes": 600,
                },
                {
                    "user_id": renu,
                    "login": "renu-dev",
                    "burned_minutes": 360,
                    "estimated_minutes": 480,
                },
            ],
        },
        {"assignee_ids": [renu]},
    ]
    result = visible_tickets(records, SimpleNamespace(user_id=maya), False)
    assert len(result) == 1
    assert result[0]["actual_minutes"] == 720
    assert result[0]["current_estimate_minutes"] == 600
    assert result[0]["github_assignees"] == ["maya-dev"]
    assert result[0]["assignee_ids"] == [maya]


def test_employee_never_sees_co_assignees_on_tickets_without_title_effort():
    maya, renu = uuid4(), uuid4()
    record = {
        "assignee_ids": [maya],
        "github_owner_ids": [maya, renu],
        "github_assignees": ["maya-dev", "renu-dev"],
        "actual_by_user": {str(maya): 60, str(renu): 120},
    }
    [visible] = visible_tickets([record], SimpleNamespace(user_id=maya), False)
    assert visible["github_owner_ids"] == [maya]
    assert visible["github_assignees"] == []
    assert visible["actual_by_user"] == {str(maya): 60}


# Values from the "MS 225 Burn Down" worksheet: 10 working days, no holidays,
# Estimation 0.5, Release 0.5, PR 1.5 and Training 0.5 days, so 7 development days.
SHEET_RULES = {
    "working_days": 10,
    "holidays": 0,
    "activity_days": {"others": 0, "estimation": 0.5, "release": 0.5, "pr": 1.5, "training": 0.5},
}


def test_sheet_header_and_available_hours_match_the_spreadsheet():
    config = sheet_config(SHEET_RULES, {"working_days": 10, "holidays": 0, "day_minutes": 480})
    assert config["dev_days"] == 7
    # Bandwidth%, planned and unplanned leave per member, and the sheet's rounded hours.
    expected = {
        "Renu": (100, 0, 0, 56),
        "Sayan": (90, 0, 0, 50),
        "Jai": (100, 2, 0, 40),
        "Mohan": (100, 0, 1, 48),
        "Ajit": (50, 0, 0, 28),
        "Monika": (0, 0, 0, 0),
        "Lipika": (37.5, 3, 0, 12),
        "Harsha": (37.5, 0, 0, 21),
    }
    for name, (bandwidth, planned, unplanned, hours) in expected.items():
        assert available_minutes(config, bandwidth, planned, unplanned) == hours * 60, name


def test_leave_lowers_team_hours_and_sheet_edits_override_approved_leave():
    config = sheet_config(SHEET_RULES, {"working_days": 10, "holidays": 0, "day_minutes": 480})
    jai, mohan = uuid4(), uuid4()
    capacity = [
        {"user_id": jai, "display_name": "Jai", "planned_leave_minutes": 960},
        {"user_id": mohan, "display_name": "Mohan", "unplanned_leave_minutes": 0},
    ]
    plans = {str(mohan): {"unplanned_leave_days": 1, "version": 2}}
    rows = {v["display_name"]: v for v in member_rows(config, capacity, plans, [])}
    assert rows["Jai"]["planned_leave_days"] == 2
    assert rows["Jai"]["leave_source"] == "approved_leave"
    assert rows["Jai"]["available_minutes"] == 40 * 60
    assert rows["Mohan"]["unplanned_leave_days"] == 1
    assert rows["Mohan"]["leave_source"] == "sheet"
    assert rows["Mohan"]["available_minutes"] == 48 * 60


def test_managers_count_towards_hours_only_when_they_own_tickets():
    config = sheet_config(SHEET_RULES, {"working_days": 10, "holidays": 0, "day_minutes": 480})
    lead, karthik = uuid4(), uuid4()
    capacity = [
        {"user_id": lead, "display_name": "Lead"},
        {"user_id": karthik, "display_name": "Karthik"},
    ]
    owned = [item("BE: Fix", assignee_ids=[karthik], current_estimate_minutes=60)]
    managers = frozenset({str(lead), str(karthik)})
    rows = {v["display_name"]: v for v in member_rows(config, capacity, {}, owned, managers)}
    assert rows["Lead"]["bandwidth_percent"] == 0 and rows["Lead"]["available_minutes"] == 0
    assert rows["Karthik"]["available_minutes"] == 56 * 60
    explicit = {str(lead): {"bandwidth_percent": 50}}
    rows = {v["display_name"]: v for v in member_rows(config, capacity, explicit, owned, managers)}
    assert rows["Lead"]["available_minutes"] == 28 * 60


def test_calendar_defaults_count_weekday_holidays():
    schedule = {(date(2026, 11, 30) + timedelta(days=i)).isoformat(): 480 for i in range(12)}
    schedule["2026-12-05"] = schedule["2026-12-06"] = 0
    schedule["2026-12-02"] = 0
    defaults = calendar_defaults(schedule, [1, 2, 3, 4, 5], 480)
    assert defaults == {"working_days": 10, "holidays": 1, "day_minutes": 480}


def test_ideal_burndown_falls_evenly_over_working_days():
    schedule = {"2026-12-04": 480, "2026-12-05": 0, "2026-12-06": 0, "2026-12-07": 480}
    assert ideal_series(schedule, 1200) == {
        "2026-12-04": 600,
        "2026-12-05": 600,
        "2026-12-06": 600,
        "2026-12-07": 0,
    }


def item(title, status="open", **extra):
    return {"item_id": uuid4(), "title": title, "status": status, "included": True} | extra


def test_ticket_rows_split_multi_assignee_issues_and_summarise_categories():
    maya, renu = uuid4(), uuid4()
    names = {str(maya): "Maya", str(renu): "Renu"}
    shared = item(
        "BE: Implement webhook validation",
        github_effort=[
            {"user_id": maya, "login": "maya-dev", "burned_minutes": 720, "estimated_minutes": 600},
            {"user_id": renu, "login": "renu-dev", "burned_minutes": 360, "estimated_minutes": 480},
        ],
    )
    done = item(
        "T: Release testing",
        "done",
        assignee_ids=[renu],
        current_estimate_minutes=120,
        actual_by_user={str(renu): 60},
    )
    held = item("Investigate", github_labels=["hold"], assignee_ids=[maya])
    lines = ticket_rows([shared, done, held], names, ended=True)
    assert [(v["owner"], v["category"], v["status"], v["first_row"]) for v in lines] == [
        ("Maya", "BE", "Spill-Over", True),
        ("Renu", "BE", "Spill-Over", False),
        ("Renu", "Test", "Done", True),
        ("Maya", "Others", "Hold", True),
    ]
    summary = {v["category"]: v for v in category_summary(lines)}
    assert summary["BE"]["total"] == 1 and summary["BE"]["burned_minutes"] == 1080
    total = summary["Total"]
    assert (total["total"], total["closed"], total["dropped_hold"], total["spilled_over"]) == (
        3,
        1,
        1,
        1,
    )
    assert total["closed_percent"] == 33.3


def test_category_and_status_rules():
    assert ticket_category({"title": "Fix it", "github_labels": ["FE"]}) == "FE"
    assert ticket_category({"title": "Automation: flow"}) == "Test"
    assert ticket_category({"title": "Something", "category": "Uncategorized"}) == "Others"
    assert sheet_status({"status": "cancelled"}, False) == "Dropped"
    assert sheet_status({"status": "in_progress"}, False) == "In progress"
    assert sheet_status({"status": "open", "github_labels": ["Invalid"]}, True) == "Invalid"


NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
TODAY = NOW.date()


def progress_block():
    maya, renu = uuid4(), uuid4()
    names = {str(maya): "Maya", str(renu): "Renu"}
    raw = [
        item(
            "Implement webhook validation",
            assignee_ids=[maya, renu],
            provider_updated_at=NOW - timedelta(days=3),
            current_estimate_minutes=1080,
            actual_minutes=1080,
            github_effort=[
                {
                    "user_id": maya,
                    "login": "maya-dev",
                    "burned_minutes": 720,
                    "estimated_minutes": 600,
                },
                {
                    "user_id": renu,
                    "login": "renu-dev",
                    "burned_minutes": 360,
                    "estimated_minutes": 480,
                },
            ],
        ),
        item(
            "Basehook validation",
            "done",
            assignee_ids=[maya],
            provider_updated_at=NOW,
            current_estimate_minutes=480,
            actual_minutes=360,
            actual_by_user={str(maya): 360},
        ),
        item("Blocked migration", blocked=True, assignee_ids=[renu], ticket_updated_at=NOW),
    ]
    tickets = [describe(v, names, NOW, TODAY, False) for v in raw]
    return {
        "project_name": "Flow",
        "sprint_name": "MS 225",
        "business_date": TODAY,
        "tickets": tickets,
        "members": member_summaries(tickets, names),
        "attention": [v for v in tickets if v["flags"]],
        "burndown": {
            "available_minutes": 6000,
            "estimated_minutes": 1560,
            "burned_minutes": 1440,
            "ideal_remaining_minutes": 3000,
            "actual_remaining_minutes": 4560,
        },
    }


def test_progress_flags_member_summaries_and_daily_summary():
    block = progress_block()
    flags = {v["title"]: v["flags"] for v in block["tickets"]}
    assert flags == {
        "Implement webhook validation": ["stale"],
        "Basehook validation": [],
        "Blocked migration": ["blocked"],
    }
    members = {m["name"]: m for m in block["members"]}
    assert members["Maya"]["burned_minutes"] == 720 + 360
    assert members["Maya"]["estimated_minutes"] == 600 + 480
    assert members["Renu"]["attention_count"] == 2
    text = render_summary(block)
    assert "1 of 3 complete" in text
    assert "behind plan" in text
    assert "Blocked migration: Blocked – Renu" in text


def test_overrun_is_flagged_as_a_delayed_activity():
    ticket = describe(
        item("Overrun", current_estimate_minutes=60, actual_minutes=120, ticket_updated_at=NOW),
        {},
        NOW,
        TODAY,
        False,
    )
    assert ticket["flags"] == ["over_estimate"]
    assert describe(
        item("Late", ticket_updated_at=NOW, due_date="2026-12-01"), {}, NOW, TODAY, False
    )["flags"] == ["delayed"]


def test_questions_route_to_scoped_facts():
    blocks = [progress_block()]
    assert answer_question(blocks, "Which tickets are blocked?")["tickets"][0]["title"] == (
        "Blocked migration"
    )
    stale = answer_question(blocks, "What has had no update recently?")
    assert [v["title"] for v in stale["tickets"]] == ["Implement webhook validation"]
    renu = answer_question(blocks, "How is Renu doing?")
    assert renu["members"][0]["name"] == "Renu"
    mine = answer_question(blocks, "show my tickets", "Maya")
    assert mine["members"][0]["name"] == "Maya"
    assert (
        "ideal remaining" in answer_question(blocks, "Are we on track with the burndown?")["answer"]
    )
    assert answer_question([], "anything")["answer"] == "No active sprints are visible to you."


def test_retro_suggestions_cover_each_field_and_skip_recorded_entries():
    block = progress_block()
    fields = {
        "positive": "What went well?",
        "blocker": "Challenges/blockers",
        "unclosed": "Review unclosed tickets",
        "improvement": "What could we improve?",
        "custom_wins": "Team wins",
    }
    result = suggest(
        {
            "fields": fields,
            "tickets": block["tickets"],
            "previous_tickets": [],
            "existing": ["Blocked migration was blocked\n- Renu"],
        }
    )
    assert set(result) == set(fields)
    assert any("Basehook validation" in v["text"] for v in result["positive"])
    assert [v["text"] for v in result["custom_wins"]] == [v["text"] for v in result["positive"]]
    assert not any("Blocked migration was blocked" in v["text"] for v in result["blocker"])
    assert any("Implement webhook validation" in v["text"] for v in result["unclosed"])
    assert all(v["source"] == "rules" and len(v["id"]) == 16 for v in result["unclosed"])


class Settings(SimpleNamespace):
    pass


def settings(webhooks=None, mail=True):
    from pydantic import SecretStr

    return Settings(
        sprint_teams_webhooks=SecretStr(webhooks) if webhooks else None,
        notification_mode="smtp" if mail else "local",
        google_app_password=SecretStr("x") if mail else None,
        google_mail_sender="sender@example.com",
    )


def test_teams_routes_accept_project_and_personal_webhooks_only_on_teams_hosts():
    project = uuid4()
    config = settings(
        json.dumps(
            {
                str(project): "https://prod.logic.azure.com/team",
                "lead@example.com": "https://x.environment.api.powerplatform.com/lead",
                "other@example.com": "http://evil",
            }
        )
    )
    assert routes(config, project, ["lead@example.com", "other@example.com"]) == [
        ("https://prod.logic.azure.com/team", {"lead@example.com", "other@example.com"}),
        ("https://x.environment.api.powerplatform.com/lead", {"lead@example.com"}),
    ]


def test_summary_falls_back_to_email_for_recipients_teams_did_not_reach(monkeypatch):
    monkeypatch.setattr("app.sprint_delivery.mail_enabled", lambda _: True)
    project = uuid4()
    config = settings('{"lead@example.com": "https://prod.logic.azure.com/lead"}')
    job = SimpleNamespace(
        id=uuid4(),
        payload={
            "kind": "sprint_summary",
            "project_id": str(project),
            "recipients": ["lead@example.com", "pm@example.com"],
            "subject": "Daily sprint summary",
            "text_body": "body",
        },
    )
    posted, mailed = [], []
    deliver_notification(
        config,
        job,
        post=lambda url, **_: posted.append(url) or SimpleNamespace(is_success=True),
        send=lambda _, **mail: mailed.append(mail["recipient"]),
    )
    assert posted == ["https://prod.logic.azure.com/lead"]
    assert mailed == ["pm@example.com"]

    def failing(url, **_):
        raise httpx.ConnectError("down")

    mailed.clear()
    deliver_notification(
        config, job, post=failing, send=lambda _, **mail: mailed.append(mail["recipient"])
    )
    assert mailed == ["lead@example.com", "pm@example.com"]

    monkeypatch.setattr("app.sprint_delivery.mail_enabled", lambda _: False)
    from app.job_queue import RetryableJobError

    with pytest.raises(RetryableJobError):
        deliver_notification(config, job, post=failing, send=lambda *_, **__: None)
