"""Verified GitHub issue deliveries into the native project and work tables."""

import asyncio
import gzip
import hmac
import io
import json
import re
from datetime import UTC
from hashlib import sha256
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import AwareDatetime, ConfigDict, Field, ValidationError

from .config import Settings
from .github_app_service import app_configured, list_org_repositories
from .github_field_fingerprints import field_changed, field_hashes, same_fields
from .job_queue import ClaimedJob, PermanentJobError, RetryableJobError, enqueue_job
from .object_storage import ObjectReference, S3Storage, require_s3
from .relational_identity import NativeActor, audit_identity
from .relational_identity_routes import Input, Reason, native_pool
from .relational_work import audit, project_scope, required, row, rows, secured

MAX_BODY = 1024 * 1024
DELIVERY_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
ISSUE_ACTIONS = {"opened", "edited", "closed", "reopened", "assigned", "unassigned", "labeled", "unlabeled"}
COMMENT_ACTIONS = {"created", "edited", "deleted"}


class RepositoryConnect(Input):
    project_id: UUID
    repository_id: int = Field(gt=0, le=2**63 - 1, strict=True)
    poll_enabled: bool = False
    write_enabled: bool = False
    full_name: str = Field(pattern=r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")


class ConnectionUpdate(Input):
    version: int = Field(ge=1)
    poll_enabled: bool
    write_enabled: bool
    reason: Reason


class ConflictResolution(Input):
    choice: Literal["keep_local", "use_provider"]
    version: int = Field(ge=1)
    reason: Reason


class GitHubIssueAuthor(Input):
    model_config = ConfigDict(extra="ignore")

    id: int = Field(gt=0, le=2**63 - 1, strict=True)


class GitHubIssueAssignee(GitHubIssueAuthor):
    login: str = Field(min_length=1, max_length=100)


class GitHubIssueLabel(Input):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=100)


class GitHubIssue(Input):
    model_config = ConfigDict(extra="ignore")

    id: int = Field(gt=0, le=2**63 - 1, strict=True)
    number: int = Field(gt=0, le=2**63 - 1, strict=True)
    title: str = Field(min_length=1, max_length=256)
    body: str | None = Field(default=None, max_length=100000)
    state: str = Field(pattern=r"^(open|closed)$")
    updated_at: AwareDatetime
    user: GitHubIssueAuthor | None = None
    assignees: list[GitHubIssueAssignee] | None = None
    labels: list[GitHubIssueLabel | str] | None = None

    def sprint_facts(self) -> dict:
        facts = {}
        if self.assignees is not None:
            facts["assignees"] = [a.model_dump() for a in self.assignees]
        if self.labels is not None:
            facts["labels"] = [
                label if isinstance(label, str) else label.name for label in self.labels
            ]
        return facts

    def fields(self) -> dict:
        from .relational_github_outbound import remove_sync_marker

        return {
            "title": self.title,
            "description": remove_sync_marker(self.body),
            "state": self.state,
        }


class GitHubCommentAuthor(GitHubIssueAuthor):
    login: str = Field(min_length=1, max_length=100)


class GitHubComment(Input):
    model_config = ConfigDict(extra="ignore")

    id: int = Field(gt=0, le=2**63 - 1, strict=True)
    body: str = Field(max_length=100000)
    user: GitHubCommentAuthor
    created_at: AwareDatetime
    updated_at: AwareDatetime


def _connect(conn: Connection, actor: NativeActor, payload: RepositoryConnect) -> dict:
    project = project_scope(conn, actor, payload.project_id, manage=True)
    if project["status"] != "active":
        raise HTTPException(409, "Only an active project can connect a repository")
    if payload.full_name.rsplit("/", 1)[-1] in {".", ".."}:
        raise HTTPException(422, "Invalid GitHub repository name")
    external_id = str(payload.repository_id)
    connection = row(
        conn,
        """
        INSERT INTO integration.connections (provider, account_key, secret_ref, state, sync_config)
        VALUES ('github', %s, 'GITHUB_WEBHOOK_SECRET', 'active', %s)
        RETURNING id, provider, account_key, state, version
        """,
        (
            f"repository:{external_id}",
            Jsonb(
                {
                    "creator_id": str(actor.user_id),
                    "poll_enabled": payload.poll_enabled,
                    "write_enabled": payload.write_enabled,
                }
            ),
        ),
    )
    repository = row(
        conn,
        """
        INSERT INTO integration.external_records
            (connection_id, kind, external_id, project_id, title, state, synced_at)
        VALUES (%s, 'repository', %s, %s, %s, 'active', transaction_timestamp())
        RETURNING id
        """,
        (connection["id"], external_id, payload.project_id, payload.full_name),
    )
    conn.execute(
        """
        INSERT INTO integration.external_links (kind, source_id, project_id)
        VALUES ('project_repository', %s, %s)
        """,
        (repository["id"], payload.project_id),
    )
    audit(conn, actor, "integration.connections", "github_connected", connection)
    return connection_details(conn, connection["id"])


def _repository(
    conn: Connection, connection_id: UUID, repository_id: int, *, lock: bool = False
) -> dict:
    query = """
        SELECT c.id, c.sync_config, r.id AS repository_id, r.title AS full_name, l.project_id
        FROM integration.connections c
        JOIN integration.external_records r ON r.connection_id = c.id AND r.kind = 'repository'
        JOIN integration.external_links l ON l.kind = 'project_repository' AND l.source_id = r.id
             AND l.project_id = r.project_id
        JOIN people.projects p ON p.id = l.project_id AND p.status = 'active'
        WHERE c.id = %s AND c.provider = 'github' AND c.state = 'active'
          AND r.state = 'active' AND r.external_id = %s
    """
    if lock:
        query += " FOR UPDATE OF c"
    return required(row(conn, query, (connection_id, str(repository_id))), "GitHub repository")


def _valid_event(content: bytes, event_type: str = "issues") -> tuple[dict, int] | None:
    try:
        raw = json.loads(content)
        if not isinstance(raw, dict):
            raise TypeError
        actions = COMMENT_ACTIONS if event_type == "issue_comment" else ISSUE_ACTIONS
        if raw.get("action") not in actions:
            return None
        repo_id = raw["repository"]["id"]
        if type(repo_id) is not int or not 0 < repo_id <= 2**63 - 1:
            raise ValueError
        return raw, repo_id
    except (TypeError, ValueError, KeyError, UnicodeError, RecursionError) as exc:
        raise HTTPException(422, "Invalid GitHub issue payload") from exc


def _receive(
    pool: ConnectionPool,
    storage: S3Storage,
    connection_id: UUID,
    delivery_id: str,
    content: bytes,
    event_type: str = "issues",
) -> dict:
    event = _valid_event(content, event_type)
    if event is None:
        return {"status": "ignored"}
    raw, repository_id = event
    try:
        issue = GitHubIssue.model_validate(raw.get("issue"))
        comment = (
            GitHubComment.model_validate(raw.get("comment"))
            if event_type == "issue_comment"
            else None
        )
    except ValidationError as exc:
        raise HTTPException(422, "Invalid GitHub issue") from exc
    key = f"native-github:{connection_id}:{delivery_id}"
    with pool.connection() as conn:
        _repository(conn, connection_id, repository_id)
        previous = row(conn, "SELECT id FROM ops.jobs WHERE dedupe_key = %s", (key,))
    if previous:
        return {"status": "duplicate", "job_id": previous["id"]}
    date = (comment or issue).updated_at.astimezone(UTC).date()
    object_key = f"raw/github/{connection_id}/{date}/{delivery_id}.json.gz"
    reference = storage.archive_json(object_key, content)
    with pool.connection() as conn:
        _repository(conn, connection_id, repository_id)
        receipt = enqueue_job(
            conn,
            kind="webhook",
            connection_id=connection_id,
            dedupe_key=key,
            payload={
                "schema": "relational",
                "connection_id": str(connection_id),
                "delivery_id": delivery_id,
                "event_type": event_type,
                "raw_object": reference,
            },
        )
    return {"status": "accepted" if receipt.inserted else "duplicate", "job_id": receipt.id}


CONNECTION_DETAILS = """
    SELECT c.id,c.provider,c.state,c.version,c.last_success_at,
           r.title AS repository,r.external_id AS repository_id,l.project_id,
           c.sync_config->'poll_enabled' = 'true'::jsonb AS poll_enabled,
           c.sync_config->'write_enabled' = 'true'::jsonb AS write_enabled
    FROM integration.connections c
    JOIN integration.external_records r ON r.connection_id=c.id AND r.kind='repository'
    JOIN integration.external_links l ON l.source_id=r.id AND l.kind='project_repository'
                                     AND l.project_id=r.project_id
    WHERE c.provider='github'
"""


def connection_details(conn, connection_id):
    result = required(
        row(conn, CONNECTION_DETAILS + " AND c.id=%s", (connection_id,)), "GitHub connection"
    )
    return {
        **result,
        "poll_enabled": bool(result["poll_enabled"]),
        "write_enabled": bool(result["write_enabled"]),
    }


def native_github_router(settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v2/integrations/github", tags=["Relational GitHub"])

    def configured(request: Request) -> S3Storage:
        if not settings.github_webhook_secret:
            raise HTTPException(503, "GitHub webhook secret is not configured")
        return require_s3(getattr(request.app.state, "object_storage", None))

    @router.get("/connections")
    def list_connections(
        request: Request, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)
    ):
        def load(conn, actor):
            return [
                {
                    **item,
                    "poll_enabled": bool(item["poll_enabled"]),
                    "write_enabled": bool(item["write_enabled"]),
                }
                for item in rows(
                    conn,
                    CONNECTION_DETAILS
                    + """ AND EXISTS (SELECT FROM people.projects p
                      WHERE p.id=l.project_id AND p.organisation_id=%s)
                    AND (%s OR EXISTS (SELECT FROM people.memberships m
                      WHERE m.project_id=l.project_id AND m.user_id=%s
                        AND tstzrange(m.valid_from,m.valid_to,'[)') @> transaction_timestamp()))
                    ORDER BY r.title,c.id LIMIT %s OFFSET %s
                """,
                    (actor.organisation_id, "ADMIN" in actor.roles, actor.user_id, limit, offset),
                )
            ]

        return secured(request, "work.read", load)

    @router.get("/repositories")
    def repositories(request: Request):
        return secured(
            request,
            "integration.manage",
            lambda _conn, _actor: list_org_repositories(settings),
            role="ADMIN",
        )

    def require_sync_config(request: Request, poll_enabled: bool, write_enabled: bool):
        if poll_enabled or write_enabled:
            require_s3(getattr(request.app.state, "object_storage", None))
            if not (app_configured(settings) or bool(settings.github_token)):
                raise HTTPException(503, "GitHub API token is not configured")

    @router.patch("/connections/{connection_id}")
    def update_connection(connection_id: UUID, payload: ConnectionUpdate, request: Request):
        def update(conn, actor):
            _connection_project(conn, actor, connection_id)
            before = connection_details(conn, connection_id)
            changed = conn.execute(
                """
                UPDATE integration.connections
                SET sync_config=sync_config || %s,updated_at=now(),version=version+1
                WHERE id=%s AND version=%s AND state='active'
            """,
                (
                    Jsonb(
                        {
                            "poll_enabled": payload.poll_enabled,
                            "write_enabled": payload.write_enabled,
                        }
                    ),
                    connection_id,
                    payload.version,
                ),
            )
            if changed.rowcount != 1:
                raise HTTPException(409, "Connection state or version changed")
            after = connection_details(conn, connection_id)
            audit(
                conn,
                actor,
                "integration.connections",
                "github_sync_configured",
                after,
                before,
                reason=payload.reason,
            )
            return after

        require_sync_config(request, payload.poll_enabled, payload.write_enabled)
        return secured(request, "integration.manage", update, role="ADMIN")

    @router.post("/connections", status_code=201)
    def connect(payload: RepositoryConnect, request: Request):
        require_s3(getattr(request.app.state, "object_storage", None))
        require_sync_config(request, payload.poll_enabled, payload.write_enabled)
        if not (settings.github_webhook_secret or payload.poll_enabled or payload.write_enabled):
            raise HTTPException(503, "Configure a GitHub webhook secret or enable API sync")
        return secured(
            request,
            "integration.manage",
            lambda conn, actor: _connect(conn, actor, payload),
            role="ADMIN",
        )

    @router.post("/connections/{connection_id}/webhook", status_code=202)
    async def webhook(connection_id: UUID, request: Request):
        storage = configured(request)
        delivery_id = request.headers.get("x-github-delivery", "")
        if not DELIVERY_ID.fullmatch(delivery_id):
            raise HTTPException(400, "Invalid GitHub delivery ID")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY:
                raise HTTPException(413, "Webhook payload too large")
            body.extend(chunk)
        expected = (
            "sha256=" + hmac.new(settings.github_webhook_secret.encode(), body, sha256).hexdigest()
        )
        signature = request.headers.get("x-hub-signature-256", "")
        if not hmac.compare_digest(expected.encode(), signature.encode()):
            raise HTTPException(401, "Invalid GitHub webhook signature")
        event_type = request.headers.get("x-github-event", "")
        if event_type not in {"issues", "issue_comment"}:
            return {"status": "ignored"}
        return await asyncio.to_thread(
            _receive,
            native_pool(request),
            storage,
            connection_id,
            delivery_id,
            bytes(body),
            event_type,
        )

    @router.get("/connections/{connection_id}/conflicts")
    def conflicts(connection_id: UUID, request: Request, limit: int = Query(50, ge=1, le=100)):
        return secured(
            request,
            "integration.manage",
            lambda conn, actor: _list_conflicts(conn, actor, connection_id, limit),
            role="ADMIN",
        )

    @router.post("/connections/{connection_id}/conflicts/{conflict_id}/resolve")
    def resolve(
        connection_id: UUID, conflict_id: UUID, payload: ConflictResolution, request: Request
    ):
        return secured(
            request,
            "integration.manage",
            lambda conn, actor: _resolve_conflict(conn, actor, connection_id, conflict_id, payload),
            role="ADMIN",
        )

    return router


def _read_delivery(storage: S3Storage, payload: dict):
    event_type = payload.get("event_type", "issues")
    try:
        reference = payload["raw_object"]
        compressed = storage.read(reference)
        with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
            raw_content = stream.read(MAX_BODY + 1)
        if len(raw_content) > MAX_BODY:
            raise ValueError
        event = _valid_event(raw_content, event_type)
        if event is None:
            raise ValueError
        raw, repository_id = event
        issue = GitHubIssue.model_validate(raw["issue"])
        comment = (
            GitHubComment.model_validate(raw["comment"]) if event_type == "issue_comment" else None
        )
        return issue, repository_id, reference, comment, raw["action"]
    except HTTPException as exc:
        if exc.status_code in {404, 422}:
            raise PermanentJobError("GITHUB_PAYLOAD_UNAVAILABLE") from exc
        raise
    except (KeyError, TypeError, ValueError, EOFError, gzip.BadGzipFile) as exc:
        raise PermanentJobError("INVALID_GITHUB_PAYLOAD") from exc


def _lease_current(conn: Connection, job: ClaimedJob, connection_id: UUID, *, lock=False) -> None:
    query = """
        SELECT 1 FROM ops.jobs
        WHERE id = %s AND connection_id = %s AND kind = 'webhook'
          AND state = 'running' AND lease_token = %s AND lease_until > clock_timestamp()
    """
    if lock:
        query += " FOR UPDATE"
    if not conn.execute(query, (job.id, connection_id, job.lease_token)).fetchone():
        raise RetryableJobError()


def _set_conflict(
    conn: Connection,
    repository: dict,
    issue: GitHubIssue,
    record: dict,
    reference: ObjectReference,
    fields: list[str],
) -> None:
    receipt = enqueue_job(
        conn,
        kind="conflict",
        connection_id=repository["id"],
        dedupe_key=f"native-github-conflict:{record['id']}:{reference['sha256']}",
        payload={
            "schema": "relational",
            "record_id": str(record["id"]),
            "item_id": str(record["item_id"]),
            "provider_updated_at": issue.updated_at.isoformat(),
            "fields": fields,
            "raw_object": reference,
        },
    )
    if receipt.inserted:
        conn.execute(
            "UPDATE ops.jobs SET state = 'awaiting_resolution' WHERE id = %s", (receipt.id,)
        )


def _native_status(provider_state: str) -> str:
    return "done" if provider_state == "closed" else "open"


def _item_fields(item: dict) -> dict:
    return {
        "title": item["title"],
        "description": item["description"] or None,
        "state": {"done": "closed", "cancelled": "cancelled"}.get(item["status"], "open"),
    }


def _write_item(
    conn: Connection,
    item: dict,
    values: dict,
    *,
    event: str,
    actor_id: UUID | None,
    reason: str,
) -> None:
    local = _item_fields(item)
    if item.get("archived_at") is not None or values == local:
        return
    status = (
        _native_status(values["state"]) if values["state"] != local["state"] else item["status"]
    )
    updated = row(
        conn,
        """
        UPDATE work.work_items SET title = %s, description = %s, status = %s,
            closed_at = CASE WHEN %s = 'done' THEN coalesce(closed_at, transaction_timestamp())
                             WHEN %s = 'cancelled' THEN closed_at ELSE NULL END,
            updated_at = transaction_timestamp(), version = version + 1
        WHERE id = %s RETURNING *
        """,
        (values["title"], values["description"], status, status, status, item["id"]),
    )
    audit_identity(
        conn,
        entity="work.work_items",
        entity_id=updated["id"],
        event=event,
        actor_id=actor_id,
        reason=reason,
        before=jsonable_encoder(item),
        after=jsonable_encoder(updated),
        version=updated["version"],
    )


def _update_existing(
    conn: Connection, repository: dict, record: dict, issue: GitHubIssue, reference: ObjectReference
) -> dict:
    previous = record["provider_updated_at"]
    if previous is not None and issue.updated_at < previous:
        return {"status": "stale"}
    incoming = issue.fields()
    if issue.updated_at == previous and same_fields(record["data"], incoming):
        if record["title"] is not None or record["state"] is not None or "_fingerprints" not in record["data"]:
            conn.execute(
                """UPDATE integration.external_records
                   SET title=NULL,state=NULL,data=%s WHERE id=%s""",
                (Jsonb(field_hashes(incoming)), record["id"]),
            )
        return {"status": "duplicate"}
    item = row(
        conn,
        "SELECT * FROM work.work_items WHERE id = %s AND project_id = %s FOR UPDATE",
        (record["item_id"], repository["project_id"]),
    )
    if item is None:
        raise PermanentJobError("GITHUB_ITEM_NOT_LINKED")
    baseline = record["agreed_data"]
    local = _item_fields(item)
    changed = {field for field, value in incoming.items() if value != baseline.get(field)}
    conflicts = sorted(
        field
        for field in changed
        if local[field] != baseline.get(field) and local[field] != incoming[field]
    )
    if issue.updated_at == previous:
        # GitHub's timestamp precision cannot order two distinct deliveries in the same second.
        conflicts = sorted(
            set(conflicts)
            | {field for field in incoming
               if field_changed(record["data"], field, incoming[field])}
        )
    if conflicts:
        _set_conflict(conn, repository, issue, record, reference, conflicts)
    else:
        values = {field: incoming[field] if field in changed else local[field] for field in local}
        _write_item(
            conn,
            item,
            values,
            event="github_updated",
            actor_id=None,
            reason="Verified GitHub delivery",
        )
    conn.execute(
        """
        UPDATE integration.external_records SET title=NULL,state=NULL,
            provider_updated_at = %s, synced_at = transaction_timestamp(),
            data = %s, agreed_data = %s, raw_payload_key = %s, raw_payload_version = %s,
            updated_at = transaction_timestamp(), version = version + 1
        WHERE id = %s
        """,
        (
            issue.updated_at,
            Jsonb(field_hashes(incoming)),
            Jsonb(baseline if conflicts else incoming),
            reference["key"],
            reference["version_id"],
            record["id"],
        ),
    )
    return {"status": "conflict" if conflicts else "updated", "item_id": item["id"]}


def _current_provider_fields(conn: Connection, record: dict) -> dict:
    """Resolve the current provider object through the native ticket link."""
    current = conn.execute(
        """SELECT g.title,g.body,g.state FROM work.work_items w
           JOIN integration.github_items g ON g.id=w.github_item_id
           WHERE w.id=%s AND g.deleted_at IS NULL""",
        (record["item_id"],),
    ).fetchone()
    if current:
        from .relational_github_outbound import remove_sync_marker

        return {"title": current[0], "description": remove_sync_marker(current[1]),
                "state": current[2]}
    legacy = record["data"]
    if all(field in legacy for field in ("title", "description", "state")):
        return legacy
    raise HTTPException(409, "GitHub issue needs reconciliation before resolving this conflict")


def _create_item(
    conn: Connection, repository: dict, issue: GitHubIssue, reference: ObjectReference
) -> dict:
    try:
        creator = UUID(repository["sync_config"]["creator_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PermanentJobError("GITHUB_CREATOR_NOT_CONFIGURED") from exc
    item = row(
        conn,
        """
        INSERT INTO work.work_items (project_id, kind, title, description, status, creator_id, closed_at, details)
        VALUES (%s, 'ticket', %s, %s, %s, %s,
            CASE WHEN %s = 'closed' THEN transaction_timestamp() END,
            jsonb_build_object('github_issue_number', %s::bigint))
        RETURNING *
        """,
        (
            repository["project_id"],
            issue.title,
            issue.fields()["description"],
            _native_status(issue.state),
            creator,
            issue.state,
            issue.number,
        ),
    )
    conn.execute(
        """
        INSERT INTO integration.external_records (
            connection_id, kind, external_id, parent_id, project_id, item_id,
            issue_number, provider_updated_at, synced_at, data, agreed_data, raw_payload_key, raw_payload_version
        )
        VALUES (%s, 'issue', %s, %s, %s, %s, %s, %s, transaction_timestamp(), %s, %s, %s, %s)
        """,
        (
            repository["id"],
            str(issue.id),
            repository["repository_id"],
            repository["project_id"],
            item["id"],
            issue.number,
            issue.updated_at,
            Jsonb(field_hashes(issue.fields())),
            Jsonb(issue.fields()),
            reference["key"],
            reference["version_id"],
        ),
    )
    audit_identity(
        conn,
        entity="work.work_items",
        entity_id=item["id"],
        event="github_created",
        actor_id=None,
        reason="Verified GitHub delivery",
        version=item["version"],
        after=jsonable_encoder(item),
    )
    return {"status": "created", "item_id": item["id"]}


def apply_github_issue(
    conn: Connection, repository: dict, issue: GitHubIssue, reference: ObjectReference
) -> dict:
    """Apply an archived issue from either a webhook or a polling page."""
    record = row(
        conn,
        """
        SELECT * FROM integration.external_records
        WHERE connection_id = %s AND kind = 'issue' AND external_id = %s
        FOR UPDATE
        """,
        (repository["id"], str(issue.id)),
    )
    if record and (
        record["parent_id"] != repository["repository_id"]
        or record["project_id"] != repository["project_id"]
    ):
        raise PermanentJobError("GITHUB_ISSUE_SCOPE_CHANGED")
    if record:
        result = _update_existing(conn, repository, record, issue, reference)
    else:
        from .relational_github_outbound import recover_outbound_item

        recovered = recover_outbound_item(conn, repository, issue, reference)
        result = (
            recovered if recovered is not None else _create_item(conn, repository, issue, reference)
        )
    facts = issue.sprint_facts()
    if facts and result["status"] != "stale":
        conn.execute(
            """
            UPDATE integration.external_records SET sprint_facts=sprint_facts || %s
            WHERE connection_id=%s AND kind='issue' AND external_id=%s
              AND sprint_facts IS DISTINCT FROM sprint_facts || %s
        """,
            (Jsonb(facts), repository["id"], str(issue.id), Jsonb(facts)),
        )
    return result


def apply_github_comment(conn, repository, issue, comment, action, reference) -> dict:
    # The webhook transaction locks the repository connection before applying deliveries.
    linked_issue = row(
        conn,
        """
        SELECT id,item_id FROM integration.external_records
        WHERE connection_id=%s AND kind='issue' AND external_id=%s
          AND parent_id=%s AND project_id=%s
    """,
        (repository["id"], str(issue.id), repository["repository_id"], repository["project_id"]),
    )
    if not linked_issue:
        apply_github_issue(conn, repository, issue, reference)
        linked_issue = row(
            conn,
            """
            SELECT id,item_id FROM integration.external_records
            WHERE connection_id=%s AND kind='issue' AND external_id=%s
        """,
            (repository["id"], str(issue.id)),
        )
    record = row(
        conn,
        """
        SELECT * FROM integration.external_records
        WHERE connection_id=%s AND kind='comment' AND external_id=%s
    """,
        (repository["id"], str(comment.id)),
    )
    if record:
        if (
            record["parent_id"] != linked_issue["id"]
            or record["item_id"] != linked_issue["item_id"]
        ):
            raise PermanentJobError("GITHUB_COMMENT_SCOPE_CHANGED")
        if record["state"] == "deleted" or (
            action != "deleted" and record["provider_updated_at"] >= comment.updated_at
        ):
            return {"status": "stale"}
        conn.execute(
            """
            UPDATE integration.external_records SET state=%s,provider_updated_at=%s,
                synced_at=now(),updated_at=now(),version=version+1,
                raw_payload_key=%s,raw_payload_version=%s WHERE id=%s
        """,
            (
                "deleted" if action == "deleted" else "active",
                comment.updated_at,
                reference["key"],
                reference["version_id"],
                record["id"],
            ),
        )
        return {"status": action, "item_id": linked_issue["item_id"]}

    identity = row(
        conn,
        """
        INSERT INTO integration.external_identities (connection_id,external_account_id,login)
        VALUES (%s,%s,%s) ON CONFLICT (connection_id,external_account_id) DO NOTHING RETURNING id
    """,
        (repository["id"], str(comment.user.id), comment.user.login),
    )
    if not identity:
        identity = row(
            conn,
            """
            SELECT id FROM integration.external_identities WHERE connection_id=%s AND external_account_id=%s
        """,
            (repository["id"], str(comment.user.id)),
        )
    conn.execute(
        """
        INSERT INTO integration.external_records
            (connection_id,kind,external_id,parent_id,project_id,item_id,author_identity_id,
             state,occurred_at,provider_updated_at,synced_at,raw_payload_key,raw_payload_version)
        VALUES (%s,'comment',%s,%s,%s,%s,%s,%s,%s,now(),%s,%s)
    """,
        (
            repository["id"],
            str(comment.id),
            linked_issue["id"],
            repository["project_id"],
            linked_issue["item_id"],
            identity["id"],
            "deleted" if action == "deleted" else "active",
            comment.created_at,
            comment.updated_at,
            reference["key"],
            reference["version_id"],
        ),
    )
    return {"status": action, "item_id": linked_issue["item_id"]}


def apply_github_webhook(pool: ConnectionPool, storage: S3Storage, job: ClaimedJob) -> dict:
    issue, repo_id, reference, comment, action = _read_delivery(storage, job.payload)
    try:
        connection_id = UUID(job.payload["connection_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PermanentJobError("GITHUB_CONNECTION_NOT_CONFIGURED") from exc
    with pool.connection() as conn:
        _lease_current(conn, job, connection_id, lock=True)
        try:
            repository = _repository(conn, connection_id, repo_id, lock=True)
        except HTTPException as exc:
            raise PermanentJobError("GITHUB_REPOSITORY_NOT_LINKED") from exc
        if comment is None:
            result = apply_github_issue(conn, repository, issue, reference)
        else:
            result = apply_github_comment(conn, repository, issue, comment, action, reference)
        from .canonical_github_sync import _upsert_comment, _upsert_item, _upsert_repository

        _upsert_repository(conn, {
            "id": repo_id, "fullName": repository["full_name"],
            "private": None, "hasIssues": None, "url": None,
        })
        canonical_id = _upsert_item(conn, repo_id, {**issue.model_dump(mode="json"),
                                                    "number": issue.number}, "issues")
        if result.get("item_id"):
            conn.execute(
                """UPDATE work.work_items SET github_item_id=%s
                   WHERE id=%s AND github_item_id IS NULL""",
                (canonical_id, result["item_id"]),
            )
        if comment is not None:
            _upsert_comment(conn, repo_id, {
                **comment.model_dump(mode="json"),
                "issue_url": f"https://api.github.com/repos/{repository['full_name']}/issues/{issue.number}",
            }, "conversation")
            if action == "deleted":
                conn.execute(
                    """UPDATE integration.github_comments SET deleted_at=now()
                       WHERE kind='conversation' AND github_id=%s""", (comment.id,),
                )
        conn.execute(
            "UPDATE integration.connections SET last_success_at = transaction_timestamp() WHERE id = %s",
            (connection_id,),
        )
        _lease_current(conn, job, connection_id)
        return result


def _connection_project(conn: Connection, actor: NativeActor, connection_id: UUID) -> UUID:
    connection = required(
        row(
            conn,
            """
            SELECT l.project_id FROM integration.connections c
            JOIN integration.external_records r ON r.connection_id = c.id AND r.kind = 'repository'
            JOIN integration.external_links l ON l.source_id = r.id
                AND l.kind = 'project_repository' AND l.project_id = r.project_id
            WHERE c.id = %s AND c.provider = 'github'
            """,
            (connection_id,),
        ),
        "GitHub connection",
    )
    project_scope(conn, actor, connection["project_id"], manage=True)
    return connection["project_id"]


def _list_conflicts(
    conn: Connection, actor: NativeActor, connection_id: UUID, limit: int
) -> list[dict]:
    _connection_project(conn, actor, connection_id)
    return rows(
        conn,
        """
        SELECT id, state, version, created_at, payload->>'item_id' AS item_id,
               payload->'fields' AS fields, payload->>'provider_updated_at' AS provider_updated_at,
               payload->>'resolution' AS resolution
        FROM ops.jobs
        WHERE connection_id = %s AND kind = 'conflict' AND payload->>'schema' = 'relational'
            AND split_part(dedupe_key, ':', 1) = 'native-github-conflict'
        ORDER BY created_at DESC, id DESC LIMIT %s
        """,
        (connection_id, limit),
    )


def _resolve_conflict(
    conn: Connection,
    actor: NativeActor,
    connection_id: UUID,
    conflict_id: UUID,
    resolution: ConflictResolution,
) -> dict:
    project_id = _connection_project(conn, actor, connection_id)
    conflict = required(
        row(
            conn,
            """
            SELECT id, version, state, payload FROM ops.jobs
            WHERE id = %s AND connection_id = %s AND kind = 'conflict'
                AND payload->>'schema' = 'relational'
                AND split_part(dedupe_key, ':', 1) = 'native-github-conflict'
            """,
            (conflict_id, connection_id),
        ),
        "GitHub conflict",
    )
    if conflict["state"] != "awaiting_resolution" or conflict["version"] != resolution.version:
        raise HTTPException(409, "Conflict version is stale or already resolved")
    payload = conflict["payload"]
    record = required(
        row(
            conn,
            """
            SELECT id, item_id, data, agreed_data, raw_payload_key, raw_payload_version
            FROM integration.external_records
            WHERE id = %s AND connection_id = %s AND project_id = %s AND kind = 'issue'
            FOR UPDATE
            """,
            (payload["record_id"], connection_id, project_id),
        ),
        "Linked GitHub issue",
    )
    archived = payload["raw_object"]
    latest = (
        record["raw_payload_key"] == archived["key"]
        and record["raw_payload_version"] == archived["version_id"]
    )
    if resolution.choice == "use_provider":
        if not latest:
            raise HTTPException(409, "A newer provider delivery superseded this conflict")
        item = required(
            row(
                conn,
                "SELECT * FROM work.work_items WHERE id = %s AND project_id = %s FOR UPDATE",
                (record["item_id"], project_id),
            ),
            "Linked work item",
        )
        provider = _current_provider_fields(conn, record)
        desired = {
            field: (
                provider[field]
                if field in payload["fields"]
                or provider[field] != record["agreed_data"].get(field)
                else local
            )
            for field, local in _item_fields(item).items()
        }
        _write_item(
            conn,
            item,
            desired,
            event="github_conflict_provider_applied",
            actor_id=actor.user_id,
            reason=resolution.reason,
        )
    if latest:
        provider = _current_provider_fields(conn, record)
        conn.execute(
            """
            UPDATE integration.external_records SET agreed_data = %s,
                updated_at = transaction_timestamp(), version = version + 1
            WHERE id = %s
            """,
            (Jsonb(provider), record["id"]),
        )
    settled = conn.execute(
        "SELECT integration.settle_github_conflict(%s, %s, %s, %s, %s)",
        (conflict_id, connection_id, resolution.version, resolution.choice, actor.user_id),
    ).fetchone()[0]
    if not settled:
        raise HTTPException(409, "Conflict version is stale or already resolved")
    after = {"state": "succeeded", "choice": resolution.choice, "current_snapshot": latest}
    audit_identity(
        conn,
        entity="ops.jobs",
        entity_id=conflict_id,
        event="github_conflict_resolved",
        actor_id=actor.user_id,
        reason=resolution.reason,
        before={"state": "awaiting_resolution"},
        after=after,
        version=resolution.version + 1,
    )
    return {"id": conflict_id, "version": resolution.version + 1, **after}
