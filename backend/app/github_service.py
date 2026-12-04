"""Repository-scoped GitHub issues, verified writes, and signed webhook ingestion."""

import gzip
import hashlib
import hmac
import json
import re
from datetime import UTC, datetime
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import HTTPException

from .audit_service import append_audit
from .object_storage import ObjectReference, S3Storage
from .services import active_project_grant, find, now, require_project, ticket_view

REPO_PART = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
API_ROOT = "https://api.github.com"
CREATE_MARKER = re.compile(r"\n\n<!-- acuityflow-create:([a-f0-9-]{36}) -->\Z")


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


def _get_with_body(client: httpx.Client, path: str, params: dict | None = None):
    try:
        response = client.get(path, params=params)
        response.raise_for_status()
        return response.json(), response.content
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "GitHub request failed") from exc


def _get(client: httpx.Client, path: str, params: dict | None = None):
    return _get_with_body(client, path, params)[0]


def connect_repository(
    store,
    actor: dict,
    project_id: str,
    owner: str,
    repo: str,
    token: str,
    client: httpx.Client | None = None,
    *,
    enable_writes: bool = False,
    auth_mode: str = "SHARED_TOKEN",
    installation_id: int | None = None,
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
                "secret_ref": "github:user" if auth_mode == "USER" else "env:GITHUB_TOKEN",
                "auth_mode": auth_mode,
                "installation_id": installation_id,
                "capabilities": {
                    "tickets": True,
                    "sprints": False,
                    "prs": False,
                    "native_worklogs": False,
                    "write_tickets": enable_writes,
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
    actor_id: str | None = None,
    expected_local_version: int | None = None,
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
    body = str(issue.get("body") or "")
    marker = CREATE_MARKER.search(body)
    command = find(tables["outbox"], marker[1]) if marker else None
    if command and (
        command.get("kind") != "GITHUB_CREATE"
        or command["connection_id"] != connection["id"]
        or command.get("external_id") not in {None, external_id}
    ):
        command = None
    if command:
        body = body[: marker.start()]
    try:
        updated = datetime.fromisoformat(issue["updated_at"])
        if updated.tzinfo is None:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise HTTPException(502, "GitHub issue timestamp is invalid") from exc
    fields = {
        "title": str(issue.get("title") or "Untitled issue")[:300],
        "description": body[:10000],
        "canonical_status": "DONE" if issue["state"] == "closed" else "TODO",
        "raw_status": issue["state"],
        "source_url": issue.get("html_url"),
        "source_updated_at": issue["updated_at"],
    }
    if existing:
        before = {key: existing.get(key) for key in fields}
        previous = datetime.fromisoformat(existing["source_updated_at"])
        if updated < previous and actor_id is not None:
            raise HTTPException(
                502, "GitHub acknowledged an older issue version. Sync before retrying."
            )
        current = actor_id is not None or expected_local_version == existing["version"]
        if updated < previous or (updated == previous and (not current or before == fields)):
            return "unchanged"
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
            "actor_employee_id": actor_id
            or (command["actor_id"] if command and command["status"] != "APPLIED" else None),
            "before": before,
            "after": fields,
            "occurred_at": issue["updated_at"],
            "ingested_at": ingested_at.isoformat(),
        }
    )
    if command and command["status"] != "APPLIED":
        ticket["created_by"] = command["actor_id"]
        command.update(status="APPLIED", ticket_id=ticket["id"], external_id=external_id)
        append_audit(
            tables,
            connection["organisation_id"],
            command["actor_id"],
            "GITHUB_TICKET_CREATED",
            "ticket",
            ticket["id"],
            after={"version": ticket["version"], "command_id": command["id"]},
            occurred_at=ingested_at,
        )
    return "updated" if existing else "created"


def _github_json(client, method, path, **kwargs):
    try:
        response = client.request(method, path, **kwargs)
    except httpx.RequestError as exc:
        raise HTTPException(
            502, "GitHub did not acknowledge the request. Sync before retrying."
        ) from exc
    if response.status_code in {401, 403, 404}:
        raise HTTPException(403, "GitHub denied access to this operation")
    if response.status_code in {409, 412}:
        raise HTTPException(409, "GitHub issue changed. Sync before retrying.")
    if response.status_code == 422:
        raise HTTPException(422, "GitHub rejected the issue fields")
    if not response.is_success:
        raise HTTPException(502, "GitHub did not acknowledge the request. Sync before retrying.")
    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(502, "Invalid GitHub response") from exc
    if not isinstance(data, dict):
        raise HTTPException(502, "Invalid GitHub response")
    return data, response.headers


def verify_identity(store, actor, connection_id, employee_id, login, proof_token):
    """Bind the account returned by a user's proof token. Persist only its stable public ID."""
    with store.transaction() as tables:
        connection, _, project_id = _context(tables, connection_id)
        require_project(tables, actor, project_id)
        if employee_id != actor["employeeId"] and actor["role"] != "ADMIN":
            raise HTTPException(403, "Only an administrator can verify another employee")
        employee = find(tables["employees"], employee_id)
        if not employee or employee["organisation_id"] != actor["organisationId"]:
            raise HTTPException(404, "Employee not found")
        if employee_id != actor["employeeId"] and not any(
            row["project_id"] == project_id
            and row["employee_id"] == employee_id
            and active_project_grant(row)
            for row in tables["project_memberships"]
        ):
            raise HTTPException(404, "Project employee not found")
        with _client(proof_token) as client:
            user, _ = _github_json(client, "GET", "/user")
        if (
            not isinstance(user.get("id"), int)
            or str(user.get("login", "")).casefold() != login.casefold()
        ):
            raise HTTPException(403, "GitHub account proof does not match the requested login")
        identities = [
            r for r in tables["employee_identities"] if r["connection_id"] == connection_id
        ]
        user_id = str(user["id"])
        for row in identities:
            if row["external_user_id"] == user_id and row["employee_id"] != employee_id:
                raise HTTPException(409, "GitHub account already linked")
            if row["employee_id"] == employee_id and row["external_user_id"] != user_id:
                raise HTTPException(409, "Employee already linked to a different GitHub account")
        row = next((r for r in identities if r["external_user_id"] == user_id), None)
        if not row:
            row = {
                "id": str(uuid4()),
                "organisation_id": connection["organisation_id"],
                "connection_id": connection_id,
                "employee_id": employee_id,
                "external_user_id": user_id,
            }
            tables["employee_identities"].append(row)
        row.update(
            login=user["login"], verified_by=actor["employeeId"], verified_at=now().isoformat()
        )
        append_audit(
            tables,
            actor["organisationId"],
            actor["employeeId"],
            "GITHUB_IDENTITY_VERIFIED",
            "employee_identity",
            row["id"],
            after={"employee_id": employee_id, "external_user_id": user_id},
        )
        return {
            "employeeId": employee_id,
            "connectionId": connection_id,
            "login": row["login"],
            "externalUserId": user_id,
        }


def _writer(tables, actor, connection_id, token):
    connection, repo, project_id = _context(tables, connection_id)
    require_project(tables, actor, project_id)
    if not connection["capabilities"].get("write_tickets"):
        raise HTTPException(403, "Writes are disabled for this GitHub connection")
    if connection.get("auth_mode") == "USER":
        user = find(tables["users"], actor["userId"])
        if not user or not user.get("github_credentials") or not user.get("github_user_id"):
            raise HTTPException(403, "Link your GitHub account before writing issues")
        if not token:
            raise HTTPException(403, "GitHub authorization is unavailable")
        return connection, repo, None
    identity = next(
        (
            r
            for r in tables["employee_identities"]
            if r["connection_id"] == connection_id
            and r["employee_id"] == actor["employeeId"]
            and r.get("verified_at")
            and r["organisation_id"] == actor["organisationId"]
        ),
        None,
    )
    if (
        not identity
        or not REPO_PART.fullmatch(identity.get("login") or "")
        or identity["login"] in {".", ".."}
    ):
        raise HTTPException(403, "A verified GitHub identity is required")
    if not token:
        raise HTTPException(503, "GitHub token is not configured")
    return connection, repo, identity


def _check_write_permission(client, repo, identity):
    repo_path = f"/repos/{repo['full_name']}"
    current_repo, _ = _github_json(client, "GET", repo_path)
    if str(current_repo.get("id")) != repo["external_repo_id"]:
        raise HTTPException(409, "Connected GitHub repository identity has changed")
    permission, _ = _github_json(
        client, "GET", f"{repo_path}/collaborators/{identity['login']}/permission"
    )
    user = permission.get("user")
    if (
        not isinstance(user, dict)
        or str(user.get("id")) != identity["external_user_id"]
        or permission.get("permission") not in {"write", "maintain", "admin"}
    ):
        raise HTTPException(403, "Employee does not have GitHub write permission")


def _created_ticket_view(tables, command):
    ticket = find(tables["tickets"], command["ticket_id"])
    join = next(
        j
        for j in tables["project_tickets"]
        if j["ticket_id"] == ticket["id"] and j["project_id"] == command["project_id"]
    )
    return ticket_view(tables, ticket, join)


def create_issue(store, actor, project_id, connection_id, title, body, key, token):
    if not title.strip() or len(body) > 10000:
        raise HTTPException(
            422, "A title and a description of at most 10000 characters are required"
        )
    with store.transaction() as tables:
        require_project(tables, actor, project_id)
        connected = [
            p["connection_id"]
            for p in tables["project_connections"]
            if p["project_id"] == project_id
            and find(tables["integration_connections"], p["connection_id"])["status"] == "ACTIVE"
        ]
        if connection_id is None and len(connected) == 1:
            connection_id = connected[0]
        if not connection_id or connection_id not in connected:
            raise HTTPException(409, "Select a live GitHub connection for this project")
        _writer(tables, actor, connection_id, token)
        if not key or not key.strip():
            raise HTTPException(422, "Idempotency-Key is required for GitHub issue creation")
        digest = hashlib.sha256(json.dumps([title, body]).encode()).hexdigest()
        command = next(
            (
                r
                for r in tables["outbox"]
                if r.get("kind") == "GITHUB_CREATE"
                and r["connection_id"] == connection_id
                and r["actor_id"] == actor["employeeId"]
                and r["idempotency_key"] == key
            ),
            None,
        )
        if command:
            if command["payload_hash"] != digest:
                raise HTTPException(
                    409, "Idempotency-Key has already been used for different fields"
                )
            if command["status"] == "APPLIED":
                return _created_ticket_view(tables, command)
            if command["status"] != "REJECTED":
                raise HTTPException(
                    409, "Creation awaiting GitHub confirmation. Sync the repository."
                )
            command["status"] = "AWAITING_CONFIRMATION"
        else:
            command = {
                "id": str(uuid4()),
                "kind": "GITHUB_CREATE",
                "organisation_id": actor["organisationId"],
                "connection_id": connection_id,
                "project_id": project_id,
                "actor_id": actor["employeeId"],
                "idempotency_key": key,
                "payload_hash": digest,
                "status": "AWAITING_CONFIRMATION",
            }
            tables["outbox"].append(command)
        command_id = command["id"]
    # The reservation survives an ambiguous response. An import or signed webhook
    # recognises this marker and attaches the existing issue to the original request.
    marker = f"\n\n<!-- acuityflow-create:{command_id} -->"
    sent = False
    try:
        with store.transaction() as tables:
            connection, repo, identity = _writer(tables, actor, connection_id, token)
            with _client(token) as client:
                if identity is not None:
                    _check_write_permission(client, repo, identity)
                sent = True
                issue, _ = _github_json(
                    client,
                    "POST",
                    f"/repos/{repo['full_name']}/issues",
                    json={"title": title, "body": body + marker},
                )
            if (
                "pull_request" in issue
                or issue.get("body") != body + marker
                or issue.get("title") != title
            ):
                raise HTTPException(502, "Unconfirmed GitHub issue creation. Sync the repository.")
            _upsert_issue(tables, connection, repo, project_id, issue, now())
            command = find(tables["outbox"], command_id)
            return _created_ticket_view(tables, command)
    except HTTPException as exc:
        if not sent or exc.status_code < 500:
            with store.transaction() as tables:
                command = find(tables["outbox"], command_id)
                if command["status"] == "AWAITING_CONFIRMATION":
                    command["status"] = "REJECTED"
        raise


def update_issue(tables, actor, ticket, join, changes, token):
    connection, repo, identity = _writer(tables, actor, ticket["connection_id"], token)
    if "blocker_reason" in changes or changes.get("canonical_status", "TODO") not in {
        "TODO",
        "DONE",
    }:
        raise HTTPException(
            422, "GitHub issues support title, description, and TODO/open or DONE/closed status"
        )
    patch = {}
    if "title" in changes:
        patch["title"] = changes["title"]
    if "description" in changes:
        patch["body"] = changes["description"] or ""
    if "canonical_status" in changes:
        patch["state"] = "closed" if changes["canonical_status"] == "DONE" else "open"
    number = ticket["external_key"].removeprefix("#")
    if not number.isdecimal():
        raise HTTPException(409, "Invalid GitHub issue number")
    issue_path = f"/repos/{repo['full_name']}/issues/{number}"
    with _client(token) as client:
        if identity is not None:
            _check_write_permission(client, repo, identity)
        remote, headers = _github_json(client, "GET", issue_path)
        remote_body = str(remote.get("body") or "")
        marker = CREATE_MARKER.search(remote_body)
        command = find(tables["outbox"], marker[1]) if marker else None
        if command and command.get("ticket_id") == ticket["id"]:
            if "body" in patch:
                patch["body"] += marker[0]
            remote_body = remote_body[: marker.start()]
        if (
            "pull_request" in remote
            or str(remote.get("id")) != ticket["external_id"]
            or remote.get("updated_at") != ticket["source_updated_at"]
            or remote.get("title") != ticket["title"]
            or remote_body[:10000] != (ticket.get("description") or "")
            or remote.get("state") != ticket["raw_status"]
        ):
            raise HTTPException(409, "GitHub issue changed. Sync before retrying.")
        acknowledged, _ = _github_json(
            client,
            "PATCH",
            issue_path,
            json=patch,
            headers={"If-Match": headers["etag"]} if headers.get("etag") else {},
        )
    if (
        "pull_request" in acknowledged
        or str(acknowledged.get("id")) != ticket["external_id"]
        or str(acknowledged.get("number")) != number
        or any(acknowledged.get(field) != value for field, value in patch.items())
    ):
        raise HTTPException(
            502, "GitHub did not confirm the requested fields. Sync the repository."
        )
    before = ticket["version"]
    _upsert_issue(
        tables, connection, repo, join["project_id"], acknowledged, now(), actor["employeeId"]
    )
    append_audit(
        tables,
        actor["organisationId"],
        actor["employeeId"],
        "GITHUB_TICKET_UPDATED",
        "ticket",
        ticket["id"],
        before={"version": before},
        after={"version": ticket["version"], "fields": sorted(changes)},
    )
    return ticket_view(tables, ticket, join)


def sync_repository(
    store,
    actor: dict,
    connection_id: str,
    token: str,
    client: httpx.Client | None = None,
    *,
    object_storage: S3Storage | None = None,
) -> dict:
    tables = store.snapshot()["tables"]
    connection, repository, project_id = _context(tables, connection_id)
    if connection["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "GitHub connection not found")
    require_project(tables, actor, project_id, manage=True)
    if not token:
        raise HTTPException(503, "GitHub token is not configured")
    owner, repo = repository["full_name"].split("/", 1)
    expected_versions = {
        t["external_id"]: t["version"]
        for t in tables["tickets"]
        if t.get("connection_id") == connection_id
    }
    issues = []
    pages = []
    run_id = str(uuid4())
    date = now().astimezone(UTC).date()
    archive_prefix = f"raw/github/{quote(connection_id, safe='')}/{date}/{run_id}"

    def fetch(live_client):
        for page in range(1, 12):
            batch, raw = _get_with_body(
                live_client,
                f"/repos/{owner}/{repo}/issues",
                {"state": "all", "per_page": 100, "page": page},
            )
            if not isinstance(batch, list):
                raise HTTPException(502, "GitHub issue response is invalid")
            if page == 11 and batch:
                raise HTTPException(422, "Repository exceeds the 1,000 issue sync limit")
            if object_storage:
                pages.append(object_storage.archive_json(f"{archive_prefix}/{page}.json.gz", raw))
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
            results[
                _upsert_issue(
                    tables,
                    connection,
                    repository,
                    project_id,
                    issue,
                    stamp,
                    expected_local_version=expected_versions.get(str(issue.get("id"))),
                )
            ] += 1
        connection["last_success_at"] = stamp.isoformat()
        if pages:
            tables.setdefault("provider_raw_runs", []).append(
                {
                    "id": run_id,
                    "organisation_id": connection["organisation_id"],
                    "connection_id": connection_id,
                    "pages": pages,
                    "created_at": stamp.isoformat(),
                }
            )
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
        return {
            "mode": "GITHUB"
            if connection["capabilities"].get("write_tickets")
            else "GITHUB_READ_ONLY",
            **results,
        }


def _delivery_exists(tables: dict, connection_id: str, delivery_id: str) -> bool:
    return any(
        row.get("connection_id") == connection_id and row.get("delivery_id") == delivery_id
        for row in tables["webhook_inbox"]
    )


def _verify_repository(repository: dict, payload: dict) -> None:
    remote_repo = payload.get("repository")
    if (
        not isinstance(remote_repo, dict)
        or str(remote_repo.get("id")) != repository["external_repo_id"]
    ):
        raise HTTPException(403, "Webhook repository mismatch")


def _apply_webhook(
    store,
    connection_id: str,
    delivery_id: str,
    event: str,
    payload: dict,
    stamp: datetime,
    reference: ObjectReference | None = None,
) -> dict:
    with store.transaction() as tables:
        connection, repository, project_id = _context(tables, connection_id)
        if _delivery_exists(tables, connection_id, delivery_id):
            return {"status": "DUPLICATE"}
        _verify_repository(repository, payload)
        status = "IGNORED"
        if event == "issues" and isinstance(payload.get("issue"), dict):
            status = _upsert_issue(
                tables, connection, repository, project_id, payload["issue"], stamp
            ).upper()
        receipt = {
            "id": str(uuid4()),
            "organisation_id": connection["organisation_id"],
            "connection_id": connection_id,
            "delivery_id": delivery_id,
            "event": event,
            "status": status,
            "received_at": stamp.isoformat(),
        }
        if reference:
            receipt["raw_object"] = reference
        tables["webhook_inbox"].append(receipt)
        return {"status": status}


def _webhook_archive_date(payload: dict, received_at: datetime):
    issue = payload.get("issue")
    if isinstance(issue, dict):
        try:
            updated = datetime.fromisoformat(issue.get("updated_at"))
            if updated.tzinfo is not None:
                return updated.astimezone(UTC).date()
        except (TypeError, ValueError):
            pass
    return received_at.astimezone(UTC).date()


def ingest_webhook(
    store,
    connection_id: str,
    secret: str,
    delivery_id: str,
    signature: str,
    event: str,
    raw: bytes,
    payload: dict,
    *,
    object_storage: S3Storage | None = None,
) -> dict:
    if not secret:
        raise HTTPException(503, "GitHub webhook secret is not configured")
    if not delivery_id or len(delivery_id) > 200:
        raise HTTPException(400, "Missing GitHub delivery ID")
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(401, "Invalid GitHub webhook signature")
    stamp = now()
    if not object_storage or event != "issues" or not isinstance(payload.get("issue"), dict):
        return _apply_webhook(store, connection_id, delivery_id, event, payload, stamp)

    tables = store.snapshot()["tables"]
    _, repository, _ = _context(tables, connection_id)
    _verify_repository(repository, payload)
    if _delivery_exists(tables, connection_id, delivery_id):
        return {"status": "DUPLICATE"}

    queue = None
    pool = getattr(store, "pool", None)
    if pool is not None:
        from .job_queue import JobQueue

        queue = JobQueue(pool)
        dedupe_key = f"github:{connection_id}:{delivery_id}"

    date = _webhook_archive_date(payload, stamp)
    key = f"raw/github/{quote(connection_id, safe='')}/{date}/{quote(delivery_id, safe='')}.json.gz"
    reference = object_storage.archive_json(key, raw)
    if queue is None:
        return _apply_webhook(store, connection_id, delivery_id, event, payload, stamp, reference)

    receipt = queue.enqueue(
        kind="webhook",
        dedupe_key=dedupe_key,
        payload={
            "connection_id": connection_id,
            "delivery_id": delivery_id,
            "event": event,
            "received_at": stamp.isoformat(),
            "raw_object": reference,
        },
    )
    return {"status": "ACCEPTED" if receipt.inserted else "DUPLICATE"}


def process_queued_webhook(store, object_storage: S3Storage, payload: dict) -> dict:
    from .job_queue import PermanentJobError

    reference = payload["raw_object"]
    try:
        raw = gzip.decompress(object_storage.read(reference))
        event_payload = json.loads(raw)
        if not isinstance(event_payload, dict):
            raise ValueError("Expected a webhook object")
        return _apply_webhook(
            store,
            payload["connection_id"],
            payload["delivery_id"],
            payload["event"],
            event_payload,
            datetime.fromisoformat(payload["received_at"]),
            reference,
        )
    except (ValueError, UnicodeError, gzip.BadGzipFile, EOFError) as exc:
        raise PermanentJobError("INVALID_WEBHOOK_ARCHIVE") from exc
    except HTTPException as exc:
        if exc.status_code in {403, 409, 422, 502}:
            raise PermanentJobError("INVALID_WEBHOOK_PAYLOAD") from exc
        raise
