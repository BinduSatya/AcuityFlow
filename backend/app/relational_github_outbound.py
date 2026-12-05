"""Explicit, durable export of native work items to a connected GitHub repository."""

import hmac
import re
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_hex
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Request
from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import ValidationError

from .config import Settings
from .github_app_service import app_configured
from .github_field_fingerprints import field_changed, field_hashes, same_fields
from .github_service import _client
from .job_queue import ClaimedJob, PermanentJobError, RetryableJobError, checkpoint_job, enqueue_job
from .object_storage import ObjectReference, S3Storage, require_s3
from .relational_github import (
    GitHubIssue,
    _item_fields,
    _repository,
    _set_conflict,
    _write_item,
)
from .relational_identity import NativeActor, audit_identity
from .relational_identity_routes import Input
from .relational_work import Version, audit, project_scope, required, row, secured

OUTBOUND_ATTEMPTS = 5
SYNC_MARKER = re.compile(r"(?:\n\n)?<!-- acuityflow-outbound:([a-f0-9-]{36}):([0-9a-f]{32}) -->\Z")
OUTBOUND_PREFIX = "native-github-outbound"
MAX_RECOVERY_PAGES = 20


class _RejectedByProvider(PermanentJobError):
    """GitHub definitively refused the request."""


class _ProviderRateLimited(RetryableJobError):
    """GitHub explicitly rejected the request before processing it."""


class SyncItem(Input):
    version: Version


def remove_sync_marker(body: str | None) -> str | None:
    return (SYNC_MARKER.sub("", body) or None) if body else None


def _marker(body: str | None) -> tuple[UUID, str] | None:
    match = SYNC_MARKER.search(body or "")
    if match:
        try:
            return UUID(match[1]), match[2]
        except ValueError:
            pass
    return None


def _with_marker(body: str | None, marker: tuple[UUID, str]) -> str:
    suffix = f"<!-- acuityflow-outbound:{marker[0]}:{marker[1]} -->"
    return f"{body}\n\n{suffix}" if body else suffix


def _allowed(conn: Connection, actor_id: UUID, item_id: UUID, connection_id: UUID) -> bool:
    return conn.execute(
        """SELECT EXISTS (
            SELECT FROM work.work_items WHERE id=%s AND archived_at IS NULL
                AND integration.github_actor_can_write(%s,id,%s)
        )""",
        (item_id, actor_id, connection_id),
    ).fetchone()[0]


def _binding(conn: Connection, connection_id: UUID, item_id: UUID, *, lock=False) -> dict | None:
    query = """
        SELECT * FROM integration.external_records
        WHERE connection_id=%s AND kind='issue' AND item_id=%s
    """
    return row(conn, query + (" FOR UPDATE" if lock else ""), (connection_id, item_id))


def _connection(conn: Connection, connection_id: UUID, *, lock=False) -> dict:
    query = """
        SELECT c.id, c.version, c.sync_config, r.external_id AS repository_external_id,
               r.title AS full_name, l.project_id
        FROM integration.connections c
        JOIN integration.external_records r ON r.connection_id=c.id AND r.kind='repository'
        JOIN integration.external_links l ON l.source_id=r.id AND l.kind='project_repository'
            AND l.project_id=r.project_id
        WHERE c.id=%s AND c.provider='github' AND c.state='active' AND r.state='active'
    """
    return required(
        row(conn, query + (" FOR UPDATE OF c" if lock else ""), (connection_id,)),
        "GitHub repository",
    )


def _public_status(job: dict) -> dict:
    return {
        "id": job["id"],
        "state": job["state"],
        "version": job["version"],
        "last_error": job["last_error"],
        "result": job["payload"].get("result"),
    }


def _read_job(conn: Connection, connection_id: UUID, job_id: UUID) -> dict | None:
    return row(
        conn,
        """
        SELECT id,state,version,last_error,payload
        FROM ops.jobs WHERE id=%s AND connection_id=%s AND kind='outbound'
            AND split_part(dedupe_key,':',1)=%s
        """,
        (job_id, connection_id, OUTBOUND_PREFIX),
    )


def _enqueue(
    conn: Connection, actor: NativeActor, connection_id: UUID, item_id: UUID, version: int
):
    repository = _connection(conn, connection_id, lock=True)
    project_scope(conn, actor, repository["project_id"])
    item = required(
        row(
            conn,
            "SELECT * FROM work.work_items WHERE id=%s AND project_id=%s",
            (item_id, repository["project_id"]),
        ),
        "Work item",
    )
    if not repository["sync_config"].get("write_enabled"):
        raise HTTPException(409, "Enable outbound sync for this repository first")
    if not _allowed(conn, actor.user_id, item_id, connection_id):
        raise HTTPException(403, "GitHub sync is outside your work item scope")
    fields = _item_fields(item)
    if fields["state"] == "cancelled":
        raise HTTPException(422, "Cancelled work items cannot be published to GitHub")
    if item["version"] != version:
        raise HTTPException(409, "Work item version changed")

    existing = row(
        conn,
        """
        SELECT id,state,version,last_error,payload FROM ops.jobs
        WHERE connection_id=%s AND kind='outbound' AND payload->>'item_id'=%s
            AND split_part(dedupe_key,':',1)=%s AND state IN ('pending','running')
        ORDER BY created_at DESC,id DESC LIMIT 1
        """,
        (connection_id, str(item_id), OUTBOUND_PREFIX),
    )
    if existing:
        if existing["payload"]["item_version"] != version:
            raise HTTPException(409, "A GitHub sync is already queued for an earlier version")
        return {**_public_status(existing), "deduplicated": True}

    binding = _binding(conn, connection_id, item_id)
    if binding and binding["agreed_data"] == fields:
        completed = row(
            conn,
            """
            SELECT id,state,version,last_error,payload FROM ops.jobs
            WHERE connection_id=%s AND kind='outbound' AND payload->>'item_id'=%s
                AND payload->'item_version'=%s AND payload ? 'result'
                AND split_part(dedupe_key,':',1)=%s AND state='succeeded'
            ORDER BY created_at DESC,id DESC LIMIT 1
            """,
            (connection_id, str(item_id), Jsonb(version), OUTBOUND_PREFIX),
        )
        if completed:
            return {**_public_status(completed), "deduplicated": True}
    if binding is None:
        ambiguous = row(
            conn,
            """
            SELECT id FROM ops.jobs WHERE connection_id=%s AND kind='outbound'
                AND split_part(dedupe_key,':',1)=%s AND payload->>'item_id'=%s
                AND payload ? 'create_attempted_at'
            LIMIT 1
            """,
            (connection_id, OUTBOUND_PREFIX, str(item_id)),
        )
        if ambiguous:
            raise HTTPException(409, "GitHub creation needs reconciliation before another attempt")
    binding_version = binding["version"] if binding else 0
    key = f"{OUTBOUND_PREFIX}:{connection_id}:{item_id}:{version}:{binding_version}:{repository['version']}"
    failed = row(
        conn,
        """
        SELECT id FROM ops.jobs WHERE state='dead' AND kind='outbound' AND connection_id=%s
            AND (dedupe_key=%s OR starts_with(dedupe_key,%s))
        ORDER BY created_at DESC,id DESC LIMIT 1
        """,
        (connection_id, key, f"{key}:retry:"),
    )
    if failed:
        key = f"{key}:retry:{failed['id']}"
    receipt = enqueue_job(
        conn,
        kind="outbound",
        dedupe_key=key,
        connection_id=connection_id,
        max_attempts=OUTBOUND_ATTEMPTS,
        payload={
            "schema": "relational",
            "connection_id": str(connection_id),
            "item_id": str(item_id),
            "item_version": version,
            "actor_id": str(actor.user_id),
            "marker_token": token_hex(16),
            "desired": fields,
        },
    )
    if receipt.inserted:
        audit(conn, actor, "work_item", "github_sync_queued", {"id": item_id, "version": version})
    return {
        **_public_status(_read_job(conn, connection_id, receipt.id)),
        "deduplicated": not receipt.inserted,
    }


def native_github_outbound_router(settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v2/integrations/github", tags=["Relational GitHub"])

    @router.post("/connections/{connection_id}/work-items/{item_id}/sync", status_code=202)
    def queue_outbound(connection_id: UUID, item_id: UUID, payload: SyncItem, request: Request):
        def queue(conn, actor):
            if not (app_configured(settings) or bool(settings.github_token)):
                raise HTTPException(503, "GitHub sync token is not configured")
            require_s3(request.app.state.object_storage)
            return _enqueue(conn, actor, connection_id, item_id, payload.version)

        return secured(request, "work.write", queue)

    @router.get("/connections/{connection_id}/outbound/{job_id}")
    def outbound_status(connection_id: UUID, job_id: UUID, request: Request):
        def read(conn, actor):
            connection = _connection(conn, connection_id)
            project_scope(conn, actor, connection["project_id"])
            job = required(_read_job(conn, connection_id, job_id), "GitHub sync")
            if (
                job["payload"]["actor_id"] != str(actor.user_id)
                and "ADMIN" not in actor.roles
                and not _allowed(
                    conn, actor.user_id, UUID(job["payload"]["item_id"]), connection_id
                )
            ):
                raise HTTPException(404, "GitHub sync not found")
            return _public_status(job)

        return secured(request, "work.read", read)

    return router


@contextmanager
def _writer_lock(pool: ConnectionPool, connection_id: UUID):
    key = f"github-outbound:{connection_id}"
    with pool.connection() as lock_conn:
        with lock_conn.transaction():
            locked = lock_conn.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s,0))", (key,)
            ).fetchone()[0]
        if not locked:
            raise RetryableJobError(2)
        try:
            yield
        finally:
            with lock_conn.transaction():
                lock_conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", (key,))


def _checkpoint(conn: Connection, job: ClaimedJob, payload: dict) -> None:
    _assert_owned(conn, job)
    if not checkpoint_job(conn, job, payload):
        raise RetryableJobError()


def _assert_owned(conn: Connection, job: ClaimedJob) -> None:
    if not conn.execute(
        """
        SELECT 1 FROM ops.jobs WHERE id=%s AND kind='outbound' AND state='running'
            AND lease_token=%s AND lease_until>clock_timestamp()
        """,
        (job.id, job.lease_token),
    ).fetchone():
        raise RetryableJobError()


def _load(conn, job, connection_id, item_id, actor_id, *, lock=False):
    _assert_owned(conn, job)
    try:
        connection = _connection(conn, connection_id, lock=lock)
    except HTTPException as exc:
        raise PermanentJobError("GITHUB_REPOSITORY_NOT_LINKED") from exc
    if not _allowed(conn, actor_id, item_id, connection_id):
        raise PermanentJobError("GITHUB_OUTBOUND_PERMISSION_REVOKED")
    item = row(conn, "SELECT * FROM work.work_items WHERE id=%s", (item_id,))
    if (
        item["version"] != job.payload["item_version"]
        or _item_fields(item) != job.payload["desired"]
    ):
        raise PermanentJobError("GITHUB_OUTBOUND_VERSION_CHANGED")
    return connection, _binding(conn, connection_id, item_id, lock=lock)


def _retry_delay(headers: httpx.Headers) -> float | None:
    try:
        if "retry-after" in headers:
            return max(1, int(headers["retry-after"]))
        if headers.get("x-ratelimit-remaining") == "0":
            return max(1, int(headers["x-ratelimit-reset"]) - datetime.now(UTC).timestamp())
    except (ValueError, KeyError):
        return None
    return None


def _request(client: httpx.Client, method: str, path: str, **kwargs) -> httpx.Response:
    try:
        response = client.request(method, path, **kwargs)
    except httpx.RequestError as exc:
        raise RetryableJobError() from exc
    if response.is_success:
        return response
    delay = _retry_delay(response.headers)
    if response.status_code == 429 or (response.status_code == 403 and delay is not None):
        raise _ProviderRateLimited(delay)
    if response.status_code == 409 or response.status_code >= 500:
        raise RetryableJobError(delay)
    raise _RejectedByProvider(
        "GITHUB_OUTBOUND_DENIED"
        if response.status_code in {401, 403, 404}
        else "GITHUB_OUTBOUND_REJECTED"
    )


def _issue(response: httpx.Response) -> GitHubIssue:
    try:
        payload = response.json()
        if not isinstance(payload, dict) or "pull_request" in payload:
            raise ValueError("Expected issue")
        return GitHubIssue.model_validate(payload)
    except (ValueError, ValidationError) as exc:
        raise RetryableJobError() from exc


def _provider_repository(client: httpx.Client, connection: dict) -> str:
    external_id = connection["repository_external_id"]
    if not external_id.isascii() or not external_id.isdecimal():
        raise PermanentJobError("GITHUB_WRONG_REPOSITORY")
    response = _request(client, "GET", f"/repositories/{external_id}")
    try:
        payload = response.json()
        if (
            type(payload["id"]) is not int
            or str(payload["id"]) != external_id
            or payload["full_name"].casefold() != connection["full_name"].casefold()
        ):
            raise ValueError("Repository identity mismatch")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise PermanentJobError("GITHUB_WRONG_REPOSITORY") from exc
    return f"/repos/{connection['full_name']}/issues"


def _provider_actor(client: httpx.Client) -> int:
    response = _request(client, "GET", "/user")
    try:
        actor_id = response.json()["id"]
        if type(actor_id) is not int or actor_id <= 0:
            raise ValueError("Invalid GitHub account")
    except (KeyError, TypeError, ValueError) as exc:
        raise PermanentJobError("GITHUB_OUTBOUND_AUTHOR_UNVERIFIED") from exc
    return actor_id


def _matches_create(issue: GitHubIssue, job_id: UUID, intent: dict) -> bool:
    marker = _marker(issue.body)
    author = issue.user
    return bool(
        marker
        and marker[0] == job_id
        and hmac.compare_digest(marker[1], intent["marker_token"])
        and author is not None
        and author.id == intent.get("create_author_id")
        and issue.title == intent["desired"]["title"]
        and remove_sync_marker(issue.body) == intent["desired"]["description"]
    )


def _known_create(client: httpx.Client, path: str, job: ClaimedJob) -> tuple[GitHubIssue, bytes]:
    """A possibly accepted creation can be discovered, but never issued a second time."""
    cutoff = datetime.fromisoformat(job.payload["create_attempted_at"]) - timedelta(minutes=10)
    for page in range(1, MAX_RECOVERY_PAGES + 1):
        response = _request(
            client,
            "GET",
            path,
            params={
                "state": "all",
                "sort": "created",
                "direction": "desc",
                "per_page": 100,
                "page": page,
            },
        )
        try:
            records = response.json()
            if not isinstance(records, list):
                raise TypeError("Expected issue page")
            for raw in records:
                marker = _marker(raw.get("body"))
                if "pull_request" not in raw and marker and marker[0] == job.id:
                    issue = GitHubIssue.model_validate(raw)
                    if _matches_create(issue, job.id, job.payload):
                        return issue, response.content
            oldest = datetime.fromisoformat(records[-1]["created_at"]) if records else None
        except (TypeError, AttributeError, KeyError, ValueError) as exc:
            raise RetryableJobError() from exc
        if not oldest or oldest < cutoff or "next" not in response.links:
            break
    if job.attempts >= OUTBOUND_ATTEMPTS:
        raise PermanentJobError("GITHUB_CREATE_NEEDS_RECONCILIATION")
    raise RetryableJobError(15)


def _archive(
    storage: S3Storage, connection_id: UUID, job: ClaimedJob, issue: GitHubIssue, raw: bytes
):
    date = issue.updated_at.astimezone(UTC).date()
    digest = sha256(raw).hexdigest()
    return storage.archive_json(
        f"raw/github/{connection_id}/{date}/outbound/{job.id}/{digest}.json.gz", raw
    )


def recover_outbound_item(
    conn: Connection, repository: dict, issue: GitHubIssue, reference: ObjectReference
) -> dict | None:
    """Link a verified inbound issue to its previously recorded creation intent."""
    marker = _marker(issue.body)
    if not marker:
        return None
    job = _read_job(conn, repository["id"], marker[0])
    if not job or not job["payload"].get("create_attempted_at"):
        return None
    payload = job["payload"]
    if not _matches_create(issue, marker[0], payload):
        return None
    item_id = UUID(payload["item_id"])
    item = row(
        conn,
        "SELECT id,version FROM work.work_items WHERE id=%s AND project_id=%s AND kind='ticket'",
        (item_id, repository["project_id"]),
    )
    if item is None or _binding(conn, repository["id"], item_id):
        return None
    fields = issue.fields()
    conn.execute(
        """
        INSERT INTO integration.external_records (
            connection_id,kind,external_id,parent_id,project_id,item_id,issue_number,
            provider_updated_at,synced_at,data,agreed_data,raw_payload_key,raw_payload_version
        )
        VALUES (%s,'issue',%s,%s,%s,%s,%s,%s,now(),%s,%s,%s,%s)
        """,
        (
            repository["id"],
            str(issue.id),
            repository["repository_id"],
            repository["project_id"],
            item_id,
            issue.number,
            issue.updated_at,
            Jsonb(field_hashes(fields)),
            Jsonb(fields),
            reference["key"],
            reference["version_id"],
        ),
    )
    _refresh_canonical_issue(conn, repository, issue, item_id)
    audit_identity(
        conn,
        entity="work.work_items",
        entity_id=item_id,
        event="github_outbound_linked",
        actor_id=UUID(payload["actor_id"]),
        reason="Matched GitHub creation receipt",
        version=item["version"],
        after={"issue_number": issue.number, "job_id": str(job["id"])},
    )
    return {"status": "linked", "item_id": item_id}


def _refresh_canonical_issue(conn, repository, issue, native_item_id) -> None:
    from .canonical_github_sync import _upsert_item, _upsert_repository

    repository_id = conn.execute(
        "SELECT external_id::bigint FROM integration.external_records WHERE id=%s",
        (repository["repository_id"],),
    ).fetchone()[0]
    _upsert_repository(conn, {"id": repository_id, "fullName": repository["full_name"],
                              "private": None, "hasIssues": None, "url": None})
    canonical_id = _upsert_item(conn, repository_id, issue.model_dump(mode="json"), "issues")
    conn.execute(
        """UPDATE work.work_items SET github_item_id=%s
           WHERE id=%s AND github_item_id IS NULL""",
        (canonical_id, native_item_id),
    )


def _create_remote(pool, storage, client, path, job, connection_id, item_id, actor_id) -> None:
    if job.payload.get("create_attempted_at"):
        issue, raw = _known_create(client, path, job)
    else:
        intent = {
            **job.payload,
            "create_attempted_at": datetime.now(UTC).isoformat(),
            "create_author_id": _provider_actor(client),
        }
        with pool.connection() as conn:
            _, binding = _load(conn, job, connection_id, item_id, actor_id, lock=True)
            if binding:
                return
            _checkpoint(conn, job, intent)
        fields = job.payload["desired"]
        try:
            response = _request(
                client,
                "POST",
                path,
                json={
                    "title": fields["title"],
                    "body": _with_marker(
                        fields["description"], (job.id, job.payload["marker_token"])
                    ),
                },
            )
        except (_RejectedByProvider, _ProviderRateLimited):
            # Only an explicit provider rejection releases the one-time create intent.
            with pool.connection() as conn:
                _checkpoint(conn, job, job.payload)
            raise
        issue, raw = _issue(response), response.content
        if not _matches_create(issue, job.id, intent):
            raise RetryableJobError()
    reference = _archive(storage, connection_id, job, issue, raw)
    with pool.connection() as conn:
        _assert_owned(conn, job)
        connection = _connection(conn, connection_id, lock=True)
        repository = _repository(conn, connection_id, int(connection["repository_external_id"]))
        binding = _binding(conn, connection_id, item_id)
        if binding is None and recover_outbound_item(conn, repository, issue, reference) is None:
            raise PermanentJobError("GITHUB_CREATE_NEEDS_RECONCILIATION")
        if binding and binding["external_id"] != str(issue.id):
            raise PermanentJobError("GITHUB_CREATED_ISSUE_MISMATCH")


def _plan_patch(desired: dict, baseline: dict, remote: dict) -> tuple[dict, list[str]]:
    changes = {key: value for key, value in desired.items() if value != baseline.get(key)}
    conflicts = sorted(
        key for key, value in changes.items() if remote[key] not in (value, baseline.get(key))
    )
    return {key: value for key, value in changes.items() if value != remote[key]}, conflicts


def _update_observation(conn, repository, binding, issue, reference, *, written=None, conflicts=()):
    """Persist the verified provider snapshot without overriding a newer native edit."""
    remote = issue.fields()
    baseline = {**binding["agreed_data"], **(written or {})}
    current = row(
        conn,
        "SELECT * FROM work.work_items WHERE id=%s AND project_id=%s FOR UPDATE",
        (binding["item_id"], repository["project_id"]),
    )
    local = _item_fields(current)
    remote_changes = {key for key in remote if remote[key] != baseline.get(key)}
    conflicts = sorted(
        set(conflicts)
        | {key for key in remote_changes if local[key] not in (remote[key], baseline.get(key))}
    )
    if conflicts:
        _set_conflict(conn, repository, issue, binding, reference, conflicts)
    else:
        _write_item(
            conn,
            current,
            {key: remote[key] if key in remote_changes else local[key] for key in local},
            event="github_outbound_observed",
            actor_id=None,
            reason="Verified GitHub issue read",
        )
    agreed = baseline if conflicts else remote
    if (
        not same_fields(binding["data"], remote)
        or agreed != binding["agreed_data"]
        or issue.updated_at != binding["provider_updated_at"]
        or conflicts
    ):
        conn.execute(
            """
            UPDATE integration.external_records SET title=NULL,state=NULL,
                data=%s,agreed_data=%s,
                provider_updated_at=%s,synced_at=now(),raw_payload_key=%s,raw_payload_version=%s,
                updated_at=now(),version=version+1 WHERE id=%s
            """,
            (
                Jsonb(field_hashes(remote)),
                Jsonb(agreed),
                issue.updated_at,
                reference["key"],
                reference["version_id"],
                binding["id"],
            ),
        )
    _refresh_canonical_issue(conn, repository, issue, binding["item_id"])
    return not conflicts


def _has_unresolved_conflict(conn, connection_id, binding) -> bool:
    return (
        conn.execute(
            """
        SELECT 1 FROM ops.jobs
        WHERE connection_id=%s AND kind='conflict' AND state='awaiting_resolution'
            AND payload->>'record_id'=%s AND payload->'raw_object'->>'key'=%s
        """,
            (connection_id, str(binding["id"]), binding["raw_payload_key"]),
        ).fetchone()
        is not None
    )


def _checkpoint_result(conn, job, item_id, number) -> None:
    _checkpoint(
        conn,
        job,
        {
            **job.payload,
            "result": {"item_id": str(item_id), "issue_number": number},
        },
    )


def _checked_binding(current, previous) -> None:
    if not current or current["id"] != previous["id"] or current["version"] != previous["version"]:
        raise RetryableJobError()


def _sync_existing(pool, storage, client, path, job, connection_id, item_id, actor_id) -> None:
    with pool.connection() as conn:
        _, binding = _load(conn, job, connection_id, item_id, actor_id)
    if not binding or not binding["issue_number"]:
        raise PermanentJobError("GITHUB_ISSUE_NOT_LINKED")
    issue_path = f"{path}/{binding['issue_number']}"
    response = _request(client, "GET", issue_path)
    remote = _issue(response)
    if str(remote.id) != binding["external_id"] or remote.number != binding["issue_number"]:
        raise PermanentJobError("GITHUB_WRONG_ISSUE")
    reference = _archive(storage, connection_id, job, remote, response.content)
    desired = job.payload["desired"]
    with pool.connection() as conn:
        connection, current = _load(conn, job, connection_id, item_id, actor_id, lock=True)
        _checked_binding(current, binding)
        repository = _repository(conn, connection_id, int(connection["repository_external_id"]))
        baseline = current["agreed_data"]
        fields = remote.fields()
        changes, conflicts = _plan_patch(desired, baseline, fields)
        previous = current["provider_updated_at"]
        if previous is not None and remote.updated_at < previous:
            raise RetryableJobError()
        if remote.updated_at == previous:
            # Guard same-second GitHub changes, but tolerate convergence on the requested
            # local value after an ambiguous PATCH.
            conflicts = sorted(
                set(conflicts)
                | {
                    key
                    for key in fields
                    if field_changed(current["data"], key, fields[key])
                    and fields[key] != desired[key]
                }
            )
        if conflicts:
            _update_observation(conn, repository, current, remote, reference, conflicts=conflicts)
        elif _has_unresolved_conflict(conn, connection_id, current):
            raise PermanentJobError("GITHUB_WRITE_CONFLICT")
        elif not changes:
            if _update_observation(conn, repository, current, remote, reference):
                _checkpoint_result(conn, job, item_id, remote.number)
                return
            conflicts = ["newer local edit"]
        _assert_owned(conn, job)
    if conflicts:
        raise PermanentJobError("GITHUB_WRITE_CONFLICT")

    payload = dict(changes)
    if "description" in payload:
        description = payload.pop("description")
        marker = _marker(remote.body)
        payload["body"] = _with_marker(description, marker) if marker else (description or "")
    # GitHub does not support a conditional PATCH for this endpoint. Re-read before
    # sending only the fields that need changing.
    checked = _issue(_request(client, "GET", issue_path))
    if (
        checked.id != remote.id
        or checked.number != remote.number
        or checked.updated_at != remote.updated_at
        or checked.body != remote.body
        or checked.fields() != fields
    ):
        raise RetryableJobError()
    with pool.connection() as conn:
        _, checked_binding = _load(conn, job, connection_id, item_id, actor_id)
        _checked_binding(checked_binding, binding)
    updated_response = _request(client, "PATCH", issue_path, json=payload)
    updated = _issue(updated_response)
    if (
        updated.id != remote.id
        or updated.number != remote.number
        or any(updated.fields()[key] != value for key, value in changes.items())
    ):
        raise RetryableJobError()
    reference = _archive(storage, connection_id, job, updated, updated_response.content)
    with pool.connection() as conn:
        _assert_owned(conn, job)
        connection = _connection(conn, connection_id, lock=True)
        repository = _repository(conn, connection_id, int(connection["repository_external_id"]))
        current = _binding(conn, connection_id, item_id, lock=True)
        _checked_binding(current, binding)
        if current["provider_updated_at"] and updated.updated_at < current["provider_updated_at"]:
            raise RetryableJobError()
        merged = _update_observation(conn, repository, current, updated, reference, written=changes)
        if merged:
            _checkpoint_result(conn, job, item_id, updated.number)
        else:
            _assert_owned(conn, job)
        audit_identity(
            conn,
            entity="work.work_items",
            entity_id=item_id,
            event="github_outbound_applied",
            actor_id=actor_id,
            reason="Confirmed GitHub issue update",
            version=job.payload["item_version"],
            after={"issue_number": updated.number},
        )
    if not merged:
        raise PermanentJobError("GITHUB_WRITE_CONFLICT")


def apply_github_outbound(
    pool: ConnectionPool, storage: S3Storage, job: ClaimedJob, token: str
) -> None:
    try:
        connection_id = UUID(job.payload["connection_id"])
        item_id = UUID(job.payload["item_id"])
        actor_id = UUID(job.payload["actor_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PermanentJobError("INVALID_GITHUB_OUTBOUND_JOB") from exc
    if job.payload.get("result"):
        with pool.connection() as conn:
            _assert_owned(conn, job)
        return
    if not token:
        raise PermanentJobError("GITHUB_OUTBOUND_TOKEN_NOT_CONFIGURED")
    with _writer_lock(pool, connection_id), _client(token) as client:
        with pool.connection() as conn:
            connection, binding = _load(conn, job, connection_id, item_id, actor_id)
        provider_path = _provider_repository(client, connection)
        if binding is None:
            _create_remote(
                pool, storage, client, provider_path, job, connection_id, item_id, actor_id
            )
            # Reload the committed intent before subsequent checkpoints.
            with pool.connection() as conn:
                job = ClaimedJob(
                    job.id,
                    job.kind,
                    _read_job(conn, connection_id, job.id)["payload"],
                    job.attempts,
                    job.lease_token,
                )
        _sync_existing(pool, storage, client, provider_path, job, connection_id, item_id, actor_id)
