"""Repository-scoped GitHub issue import and signed webhook ingestion."""

import hashlib
import hmac
import re
from datetime import datetime
from uuid import uuid4

import httpx
from fastapi import HTTPException

from .audit_service import append_audit
from .services import find, now, require_project

REPO_PART = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
API_ROOT = "https://api.github.com"


def _client(token: str) -> httpx.Client:
    return httpx.Client(
        base_url=API_ROOT,
        timeout=15,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "AcuityFlow-Backend",
        },
    )


def _get(client: httpx.Client, path: str, params: dict | None = None):
    try:
        response = client.get(path, params=params)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "GitHub request failed") from exc


def connect_repository(
    store,
    actor: dict,
    project_id: str,
    owner: str,
    repo: str,
    token: str,
    client: httpx.Client | None = None,
) -> dict:
    if (
        not REPO_PART.fullmatch(owner)
        or not REPO_PART.fullmatch(repo)
        or owner in {".", ".."}
        or repo in {".", ".."}
    ):
        raise HTTPException(422, "Invalid repository owner or name")
    tables = store.snapshot()["tables"]
    project = require_project(tables, actor, project_id, manage=True)
    if project["provider_type"] != "github":
        raise HTTPException(409, "Project is not a GitHub project")
    if not token:
        raise HTTPException(503, "GitHub token is not configured")
    if client is None:
        with _client(token) as live_client:
            remote = _get(live_client, f"/repos/{owner}/{repo}")
    else:
        remote = _get(client, f"/repos/{owner}/{repo}")
    if (
        not isinstance(remote, dict)
        or not remote.get("id")
        or remote.get("full_name", "").casefold() != f"{owner}/{repo}".casefold()
    ):
        raise HTTPException(502, "GitHub repository response is invalid")
    with store.transaction() as tables:
        require_project(tables, actor, project_id, manage=True)
        if any(
            row["project_id"] == project_id
            and find(tables["repositories"], row["repository_id"])["external_repo_id"]
            == str(remote["id"])
            for row in tables["project_repositories"]
        ):
            raise HTTPException(409, "Repository already connected to project")
        connection_id = str(uuid4())
        repository_id = str(uuid4())
        tables["integration_connections"].append(
            {
                "id": connection_id,
                "organisation_id": actor["organisationId"],
                "provider": "github",
                "external_account_id": owner,
                "secret_ref": "env:GITHUB_TOKEN",
                "capabilities": {
                    "tickets": True,
                    "sprints": False,
                    "prs": False,
                    "native_worklogs": False,
                    "write_tickets": False,
                },
                "status": "ACTIVE",
                "last_success_at": None,
            }
        )
        tables["repositories"].append(
            {
                "id": repository_id,
                "organisation_id": actor["organisationId"],
                "connection_id": connection_id,
                "external_repo_id": str(remote["id"]),
                "full_name": remote["full_name"],
                "url": remote.get("html_url"),
            }
        )
        tables["project_connections"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "project_id": project_id,
                "connection_id": connection_id,
                "external_project_id": None,
                "field_mapping": {"open": "TODO", "closed": "DONE"},
                "primary_tracker": False,
            }
        )
        tables["project_repositories"].append(
            {
                "id": str(uuid4()),
                "organisation_id": actor["organisationId"],
                "project_id": project_id,
                "repository_id": repository_id,
            }
        )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "GITHUB_REPOSITORY_CONNECTED",
            "repository",
            repository_id,
            after={"project_id": project_id, "full_name": remote["full_name"]},
        )
        return {
            "connectionId": connection_id,
            "repositoryId": repository_id,
            "fullName": remote["full_name"],
        }


def _context(tables: dict, connection_id: str) -> tuple[dict, dict, str]:
    connection = find(tables["integration_connections"], connection_id)
    if not connection or connection["provider"] != "github" or connection["status"] != "ACTIVE":
        raise HTTPException(404, "GitHub connection not found")
    repository = next(
        (row for row in tables["repositories"] if row["connection_id"] == connection_id), None
    )
    project_link = next(
        (row for row in tables["project_connections"] if row["connection_id"] == connection_id),
        None,
    )
    if not repository or not project_link:
        raise HTTPException(409, "GitHub connection is incomplete")
    return connection, repository, project_link["project_id"]


def _upsert_issue(
    tables: dict,
    connection: dict,
    repository: dict,
    project_id: str,
    issue: dict,
    ingested_at: datetime,
) -> str:
    if "pull_request" in issue:
        return "ignored"
    if not isinstance(issue.get("id"), int) or not isinstance(issue.get("number"), int):
        raise HTTPException(502, "GitHub issue response is invalid")
    if issue.get("state") not in {"open", "closed"} or not issue.get("updated_at"):
        raise HTTPException(502, "GitHub issue state is invalid")
    external_id = str(issue["id"])
    existing = next(
        (
            row
            for row in tables["tickets"]
            if row.get("connection_id") == connection["id"]
            and row.get("external_id") == external_id
        ),
        None,
    )
    if existing and datetime.fromisoformat(existing["source_updated_at"]) >= datetime.fromisoformat(
        issue["updated_at"]
    ):
        return "unchanged"
    fields = {
        "title": str(issue.get("title") or "Untitled issue")[:300],
        "description": str(issue.get("body") or "")[:10000],
        "canonical_status": "DONE" if issue["state"] == "closed" else "TODO",
        "raw_status": issue["state"],
        "source_url": issue.get("html_url"),
        "source_updated_at": issue["updated_at"],
    }
    if existing:
        before = {key: existing.get(key) for key in fields}
        existing.update(fields)
        existing["version"] += 1
        event_type = "GITHUB_ISSUE_UPDATED"
        ticket = existing
    else:
        ticket = {
            "id": str(uuid4()),
            "organisation_id": connection["organisation_id"],
            "connection_id": connection["id"],
            "repository_id": repository["id"],
            "external_id": external_id,
            "external_key": f"#{issue['number']}",
            **fields,
            "severity": "MEDIUM",
            "category": None,
            "due_at": None,
            "created_at": issue.get("created_at") or issue["updated_at"],
            "version": 1,
            "extra": {},
            "blocker_reason": None,
        }
        tables["tickets"].append(ticket)
        tables["project_tickets"].append(
            {
                "id": str(uuid4()),
                "organisation_id": connection["organisation_id"],
                "project_id": project_id,
                "ticket_id": ticket["id"],
                "provider_project_item_id": None,
                "project_fields": {},
            }
        )
        before = None
        event_type = "GITHUB_ISSUE_IMPORTED"
    tables["ticket_events"].append(
        {
            "id": str(uuid4()),
            "organisation_id": connection["organisation_id"],
            "ticket_id": ticket["id"],
            "event_type": event_type,
            "actor_employee_id": None,
            "before": before,
            "after": fields,
            "occurred_at": issue["updated_at"],
            "ingested_at": ingested_at.isoformat(),
        }
    )
    return "updated" if existing else "created"


def sync_repository(
    store, actor: dict, connection_id: str, token: str, client: httpx.Client | None = None
) -> dict:
    tables = store.snapshot()["tables"]
    connection, repository, project_id = _context(tables, connection_id)
    if connection["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "GitHub connection not found")
    require_project(tables, actor, project_id, manage=True)
    if not token:
        raise HTTPException(503, "GitHub token is not configured")
    owner, repo = repository["full_name"].split("/", 1)
    issues = []

    def fetch(live_client):
        for page in range(1, 12):
            batch = _get(
                live_client,
                f"/repos/{owner}/{repo}/issues",
                {"state": "all", "per_page": 100, "page": page},
            )
            if not isinstance(batch, list):
                raise HTTPException(502, "GitHub issue response is invalid")
            if page == 11 and batch:
                raise HTTPException(422, "Repository exceeds the 1,000 issue sync limit")
            issues.extend(batch)
            if len(batch) < 100:
                return

    if client is None:
        with _client(token) as live_client:
            fetch(live_client)
    else:
        fetch(client)
    stamp = now()
    with store.transaction() as tables:
        connection, repository, project_id = _context(tables, connection_id)
        if connection["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "GitHub connection not found")
        require_project(tables, actor, project_id, manage=True)
        results = {"created": 0, "updated": 0, "unchanged": 0, "ignored": 0}
        for issue in issues:
            results[_upsert_issue(tables, connection, repository, project_id, issue, stamp)] += 1
        connection["last_success_at"] = stamp.isoformat()
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "GITHUB_REPOSITORY_SYNCED",
            "repository",
            repository["id"],
            after=results,
            occurred_at=stamp,
        )
        return {"mode": "GITHUB_READ_ONLY", **results}


def ingest_webhook(
    store,
    connection_id: str,
    secret: str,
    delivery_id: str,
    signature: str,
    event: str,
    raw: bytes,
    payload: dict,
) -> dict:
    if not secret:
        raise HTTPException(503, "GitHub webhook secret is not configured")
    if not delivery_id or len(delivery_id) > 200:
        raise HTTPException(400, "Missing GitHub delivery ID")
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(401, "Invalid GitHub webhook signature")
    stamp = now()
    with store.transaction() as tables:
        connection, repository, project_id = _context(tables, connection_id)
        if any(
            row.get("connection_id") == connection_id and row.get("delivery_id") == delivery_id
            for row in tables["webhook_inbox"]
        ):
            return {"status": "DUPLICATE"}
        if str((payload.get("repository") or {}).get("id")) != repository["external_repo_id"]:
            raise HTTPException(403, "Webhook repository mismatch")
        status = "IGNORED"
        if event == "issues" and isinstance(payload.get("issue"), dict):
            status = _upsert_issue(
                tables, connection, repository, project_id, payload["issue"], stamp
            ).upper()
        tables["webhook_inbox"].append(
            {
                "id": str(uuid4()),
                "organisation_id": connection["organisation_id"],
                "connection_id": connection_id,
                "delivery_id": delivery_id,
                "event": event,
                "status": status,
                "received_at": stamp.isoformat(),
            }
        )
        return {"status": status}
