"""No-password demo identity selection built from the finalized Phase 2 seed tables.

This is a demo persona selector, not real authentication. Session tokens are kept in
process memory until logout or server restart; AgentCore/database-backed sessions are
intentionally deferred to the later 4B/4C work.
"""
import json
import secrets
import time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request, Response


SEED_PATH = Path(__file__).resolve().parents[1] / "data_seed_bundle" / "data" / "phase2_rows.json"
COOKIE_NAME = "acuityflow_demo_session"
SESSION_MAX_AGE = 60 * 60 * 12
_sessions: dict[str, tuple[str, float]] = {}


@lru_cache
def phase2_tables() -> dict[str, list[dict[str, Any]]]:
    with SEED_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)["tables"]


def _effective(row: dict[str, Any], now: datetime) -> bool:
    start = row.get("valid_from")
    end = row.get("valid_to")
    if start and datetime.fromisoformat(start.replace("Z", "+00:00")) > now:
        return False
    if end and datetime.fromisoformat(end.replace("Z", "+00:00")) <= now:
        return False
    return True


def list_demo_profiles() -> dict[str, Any]:
    tables = phase2_tables()
    now = datetime.now(timezone.utc)
    units = {row["id"]: row for row in tables["people.org_units"]}
    projects = {row["id"]: row for row in tables["people.projects"]}
    active_memberships = [row for row in tables["people.memberships"] if _effective(row, now)]
    active_roles = [row for row in tables["people.user_roles"] if _effective(row, now)]
    role_priority = {"ADMIN": 0, "MANAGER": 1, "EMPLOYEE": 2}

    profiles: list[dict[str, Any]] = []
    for user in tables["people.users"]:
        if user.get("status", "active").casefold() != "active":
            continue
        roles = [row["role_code"].upper() for row in active_roles if row["user_id"] == user["id"]]
        app_role = min(roles, key=lambda value: role_priority.get(value, 99)) if roles else "UNASSIGNED"
        memberships = [row for row in active_memberships if row["user_id"] == user["id"]]
        department_ids = sorted({
            row["unit_id"] for row in memberships
            if row.get("unit_id") in units and units[row["unit_id"]].get("kind") == "department"
        })
        team_ids = sorted({
            row["unit_id"] for row in memberships
            if row.get("unit_id") in units and units[row["unit_id"]].get("kind") == "team"
        })
        # A team belongs to its parent department; retain that structure even if a
        # seed row lacks a redundant department membership.
        for team_id in team_ids:
            parent_id = units[team_id].get("parent_id")
            if parent_id and parent_id not in department_ids:
                department_ids.append(parent_id)
        department_ids.sort()
        project_memberships = [
            {
                "id": projects[row["project_id"]]["id"],
                "name": projects[row["project_id"]]["name"],
                "role": row["role"].replace("_", " ").title(),
            }
            for row in memberships if row.get("project_id") in projects
        ]
        profiles.append({
            "id": user["id"],
            "display_name": user["display_name"],
            "employee_no": user.get("employee_no"),
            "status": user["status"],
            "app_role": app_role,
            # The approved seed has role codes, not an HR job title/designation.
            "designation": None,
            "department_ids": department_ids,
            "department_names": [units[unit_id]["name"] for unit_id in department_ids if unit_id in units],
            "team_ids": team_ids,
            "team_names": [units[unit_id]["name"] for unit_id in team_ids if unit_id in units],
            "project_memberships": project_memberships,
        })

    departments = []
    for department in sorted(
        (row for row in units.values() if row.get("kind") == "department" and row.get("status", "active") == "active"),
        key=lambda row: row["name"],
    ):
        department_profiles = [p for p in profiles if department["id"] in p["department_ids"]]
        children = []
        for team in sorted(
            (row for row in units.values() if row.get("kind") == "team" and row.get("parent_id") == department["id"]),
            key=lambda row: row["name"],
        ):
            children.append({
                "id": team["id"],
                "name": team["name"],
                "users": sorted(
                    [p for p in department_profiles if team["id"] in p["team_ids"]],
                    key=lambda p: p["display_name"],
                ),
            })
        in_child_team = {p["id"] for child in children for p in child["users"]}
        departments.append({
            "id": department["id"],
            "name": department["name"],
            "teams": children,
            "users": sorted(
                [p for p in department_profiles if p["id"] not in in_child_team],
                key=lambda p: p["display_name"],
            ),
        })

    grouped_ids = {p["id"] for department in departments for p in department["users"]}
    grouped_ids.update(p["id"] for department in departments for team in department["teams"] for p in team["users"])
    return {
        "departments": departments,
        "other_users": sorted([p for p in profiles if p["id"] not in grouped_ids], key=lambda p: p["display_name"]),
        "designation_available": False,
        "role_note": "The seed tables define application roles, not job titles. The badge beside each name is that user's application role.",
    }


def get_demo_profile(user_id: str) -> dict[str, Any] | None:
    tree = list_demo_profiles()
    def visit(items: list[dict[str, Any]]) -> dict[str, Any] | None:
        for item in items:
            for user in item.get("users", []):
                if user["id"] == user_id:
                    return user
            for child in item.get("teams", []):
                for user in child.get("users", []):
                    if user["id"] == user_id:
                        return user
        return None
    return visit(tree["departments"]) or next((u for u in tree["other_users"] if u["id"] == user_id), None)


def create_demo_session(user_id: str, request: Request, response: Response) -> dict[str, Any]:
    profile = get_demo_profile(user_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Choose an active demo account from the user list.")
    previous_token = request.cookies.get(COOKIE_NAME)
    if previous_token:
        _sessions.pop(previous_token, None)
    token = secrets.token_urlsafe(32)
    _sessions[token] = (user_id, time.time() + SESSION_MAX_AGE)
    response.set_cookie(
        COOKIE_NAME, token, max_age=SESSION_MAX_AGE, httponly=True,
        secure=False, samesite="strict", path="/",
    )
    return profile


def end_demo_session(request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        _sessions.pop(token, None)
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")


def require_demo_profile(request: Request) -> dict[str, Any]:
    token = request.cookies.get(COOKIE_NAME)
    session = _sessions.get(token or "")
    if session and session[1] <= time.time():
        _sessions.pop(token or "", None)
        session = None
    user_id = session[0] if session else None
    profile = get_demo_profile(user_id) if user_id else None
    if not profile:
        raise HTTPException(status_code=401, detail="Select a demo user to continue.")
    return profile


def legacy_employee_id(profile: dict[str, Any]) -> str | None:
    """Compatibility name: all agents now use the same canonical PostgreSQL UUID."""
    from services.knowledge_context import dataset
    return profile.get("id") if any(row["id"] == profile.get("id") for row in dataset()["employees"]) else None


def conversation_user_context(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "employee_id": profile["id"],
        "display_name": profile["display_name"],
        "role": profile["app_role"].replace("_", " ").title(),
        "designation": profile["designation"],
        "department": profile["department_names"],
        "teams": profile["team_names"],
        "project_memberships": profile["project_memberships"],
    }
