"""Contract and effective-date coverage for organisation administration."""

from datetime import date

from app.config import Settings
from app.main import create_app
from app.relational_capacity import rules_for
from app.relational_org_management import CompanySettings, ProjectEdit


def test_native_management_routes_are_registered():
    schema = create_app(Settings(database_url="postgresql://localhost/unused")).openapi()
    expected = {
        "/api/v2/org-units/{unit_id}": "patch",
        "/api/v2/org-units/{unit_id}/archive": "post",
        "/api/v2/projects/{project_id}": "patch",
        "/api/v2/projects/{project_id}/archive": "post",
        "/api/v2/teams/{team_id}/memberships": "post",
        "/api/v2/users/{user_id}/designation": "post",
        "/api/v2/departments/{department_id}/lead": "post",
        "/api/v2/projects/{project_id}/manager": "post",
        "/api/v2/company/settings": "put",
    }
    for path, method in expected.items():
        assert method in schema["paths"][path]


def test_company_defaults_apply_at_effective_date_with_calendar_override():
    versions = [
        {"setting_key": "sprint-calendar:company", "config": {"effective_date": "2027-01-01", "daily_minutes": 450}},
        {"setting_key": "company-settings", "config": {"effective_date": "2026-12-10", "weekdays": [1, 2, 3, 4], "daily_minutes": 420}},
    ]
    assert rules_for(({}, versions), date(2026, 12, 9))["daily_minutes"] == 480
    assert rules_for(({}, versions), date(2026, 12, 10))["daily_minutes"] == 420
    assert rules_for(({}, versions), date(2027, 1, 1))["daily_minutes"] == 450
    assert rules_for(({}, versions), date(2027, 1, 1))["weekdays"] == [1, 2, 3, 4]


def test_company_and_project_input_validation():
    assert ProjectEdit(version=1, description=None).description is None
    try:
        CompanySettings(name="Example", timezone="UTC", working_minutes_per_day=480, weekdays={0}, effective_date=date.today())
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid weekday accepted")
