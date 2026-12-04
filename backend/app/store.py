import copy
import json
import os
import tempfile
import threading
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Protocol

from .config import Settings

REFERENCE_TABLES = {
    "employees": {"organisation_id": "organisations"},
    "memberships": {
        "organisation_id": "organisations",
        "user_id": "users",
        "employee_id": "employees",
    },
    "invitations": {"organisation_id": "organisations", "employee_id": "employees"},
    "projects": {
        "organisation_id": "organisations",
        "policy_version_id": "project_policy_versions",
    },
    "project_policy_versions": {"project_id": "projects", "calendar_id": "work_calendars"},
    "manager_assignments": {"employee_id": "employees", "manager_employee_id": "employees"},
    "employee_identities": {"employee_id": "employees", "connection_id": "integration_connections"},
    "project_memberships": {"project_id": "projects", "employee_id": "employees"},
    "project_connections": {"project_id": "projects", "connection_id": "integration_connections"},
    "project_repositories": {"project_id": "projects", "repository_id": "repositories"},
    "sprints": {"project_id": "projects"},
    "sprint_managers": {"sprint_id": "sprints", "employee_id": "employees"},
    "sprint_tickets": {"sprint_id": "sprints", "project_ticket_id": "project_tickets"},
    "project_tickets": {"project_id": "projects", "ticket_id": "tickets"},
    "ticket_assignments": {"project_ticket_id": "project_tickets", "employee_id": "employees"},
    "ticket_comments": {"ticket_id": "tickets", "author_employee_id": "employees"},
    "ticket_dependencies": {"from_ticket_id": "tickets", "to_ticket_id": "tickets"},
    "ticket_events": {"ticket_id": "tickets"},
    "worklogs": {"employee_id": "employees", "ticket_id": "tickets"},
    "leave_requests": {"employee_id": "employees"},
    "leave_days": {"leave_id": "leave_requests"},
    "sprint_capacity": {
        "sprint_id": "sprints",
        "employee_id": "employees",
        "policy_version_id": "project_policy_versions",
    },
    "sprint_daily_snapshots": {"sprint_id": "sprints", "employee_id": "employees"},
    "daily_checkins": {"employee_id": "employees", "project_id": "projects"},
    "retrospectives": {"sprint_id": "sprints", "employee_id": "employees"},
    "retro_responses": {"retro_id": "retrospectives"},
    "retro_actions": {"retro_id": "retrospectives", "owner_employee_id": "employees"},
    "evidence": {"employee_id": "employees"},
    "evidence_manager_links": {"evidence_id": "evidence", "manager_id": "employees"},
    "review_templates": {"owner_employee_id": "employees", "target_employee_id": "employees"},
    "review_metrics": {"template_id": "review_templates"},
    "review_cycles": {"creator_id": "employees", "template_id": "review_templates"},
    "review_assignments": {
        "cycle_id": "review_cycles",
        "employee_id": "employees",
        "reviewer_id": "employees",
    },
    "review_assignment_projects": {"assignment_id": "review_assignments", "project_id": "projects"},
    "review_cycle_exceptions": {"cycle_id": "review_cycles", "employee_id": "employees"},
    "review_forms": {"assignment_id": "review_assignments", "author_id": "employees"},
    "review_responses": {"form_id": "review_forms", "metric_id": "review_metrics"},
    "review_results": {"cycle_id": "review_cycles", "employee_id": "employees"},
    "notifications": {"recipient_id": "employees"},
    "action_proposals": {
        "actor_employee_id": "employees",
        "project_id": "projects",
        "ticket_id": "tickets",
    },
    "auth_sessions": {"membership_id": "memberships"},
    "password_reset_tokens": {"user_id": "users"},
}


def validate(data: dict) -> None:
    if not isinstance(data.get("metadata"), dict) or not isinstance(data.get("tables"), dict):
        raise TypeError("Missing dataset envelope")
    tables = data["tables"]
    ids = {}
    for name, rows in tables.items():
        if not isinstance(rows, list):
            raise TypeError(f"{name}: expected list")
        row_ids = [row.get("id") for row in rows]
        if any(not isinstance(value, str) or not value for value in row_ids):
            raise ValueError(f"{name}: invalid id")
        if len(set(row_ids)) != len(row_ids):
            raise ValueError(f"{name}: duplicate id")
        ids[name] = set(row_ids)
    for name, rows in tables.items():
        if name not in {"organisations", "users"}:
            for row in rows:
                if row.get("organisation_id") not in ids["organisations"]:
                    raise ValueError(f"{name}/{row['id']}: missing organisation")
    for name, fields in REFERENCE_TABLES.items():
        for row in tables[name]:
            for field, target in fields.items():
                value = row.get(field)
                if value is not None and value not in ids[target]:
                    raise ValueError(f"{name}/{row['id']}: missing {field}={value}")
                if value is not None and row.get("organisation_id") is not None:
                    target_row = next(item for item in tables[target] if item["id"] == value)
                    if (
                        target_row.get("organisation_id") is not None
                        and target_row["organisation_id"] != row["organisation_id"]
                    ):
                        raise ValueError(f"{name}/{row['id']}: cross-organisation {field}")
            org = row.get("organisation_id")
            if org is not None and org not in ids["organisations"]:
                raise ValueError(f"{name}/{row['id']}: missing organisation")


class Store(Protocol):
    def snapshot(self) -> dict: ...

    def transaction(self) -> AbstractContextManager[dict]: ...


def load_dataset(source: Path) -> dict:
    with source.open(encoding="utf-8") as stream:
        data = json.load(stream)
    validate(data)
    return data


def initial_dataset(seed: Path, demo_password: str) -> dict:
    from .security import hash_password

    data = load_dataset(seed)
    for user in data["tables"]["users"]:
        if user["status"] == "ACTIVE" and user["password_hash"] is None:
            user["password_hash"] = hash_password(demo_password)
    return data


class JsonStore:
    def __init__(self, seed: Path, runtime: Path, demo_password: str):
        self.runtime = runtime
        self.lock = threading.RLock()
        if runtime.exists():
            self.data = load_dataset(runtime)
        else:
            self.data = initial_dataset(seed, demo_password)
            self._save(self.data)

    def _save(self, data: dict) -> None:
        self.runtime.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.runtime.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.runtime)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def snapshot(self) -> dict:
        with self.lock:
            return copy.deepcopy(self.data)

    @contextmanager
    def transaction(self):
        with self.lock:
            working = copy.deepcopy(self.data)
            yield working["tables"]
            validate(working)
            self._save(working)
            self.data = working


@contextmanager
def open_store(settings: Settings, *, bootstrap: bool = True):
    seed = settings.absolute(settings.seed_file)
    if not settings.database_url:
        yield JsonStore(seed, settings.absolute(settings.runtime_file), settings.demo_password)
        return

    from .postgres_store import PostgresStore

    with PostgresStore(settings.database_url) as store:
        if bootstrap:
            store.bootstrap(seed, settings.demo_password)
        validate(store.snapshot())
        yield store
