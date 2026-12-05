"""Durable initial and incremental reconciliation for native GitHub issue connections."""

import gzip
import io
import json
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from .config import Settings
from .github_app_service import app_configured
from .github_service import _client
from .job_queue import ClaimedJob, PermanentJobError, RetryableJobError, checkpoint_job, enqueue_job
from .object_storage import S3Storage
from .relational_github import GitHubIssue, _connection_project, _repository, apply_github_issue
from .relational_identity_routes import Input
from .relational_work import required, row, rows, secured

PAGE_TASK = "native_github_poll_page"
SCHEDULE_TASK = "native_github_poll_due"
PAGE_SIZE = 50
MAX_PAGES = 10_000
MAX_BODY = 16 * 1024 * 1024
CURSOR_OVERLAP = timedelta(minutes=5)
POLL_INTERVAL = timedelta(hours=6)
FULL_NAME = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")


class SyncRequest(Input):
    full: bool = False


def _poll_repository(conn, connection_id):
    return row(
        conn,
        """
        SELECT c.id, c.issues_polled_through, r.title AS full_name, r.external_id,
               c.sync_config->'poll_enabled' = 'true'::jsonb AS poll_enabled,
               transaction_timestamp() AS started_at
        FROM integration.connections c
        JOIN integration.external_records r ON r.connection_id = c.id AND r.kind = 'repository'
        JOIN integration.external_links l ON l.kind = 'project_repository' AND l.source_id = r.id
            AND l.project_id = r.project_id
        JOIN people.projects p ON p.id = l.project_id AND p.status = 'active'
        WHERE c.id = %s AND c.provider = 'github' AND c.state = 'active' AND r.state = 'active'
        """,
        (connection_id,),
    )


def _start(conn, repository, *, full=False):
    connection_id = repository["id"]
    active = row(
        conn,
        """SELECT id, payload->>'run_id' AS run_id
           FROM ops.jobs WHERE connection_id = %s AND kind = 'scheduled'
             AND payload->>'task' = %s AND state IN ('running', 'pending')
           ORDER BY created_at DESC, id DESC LIMIT 1""",
        (connection_id, PAGE_TASK),
    )
    if active:
        return {"run_id": active["run_id"], "job_id": active["id"], "queued": False}
    previous = row(
        conn,
        """SELECT id FROM ops.jobs WHERE connection_id = %s AND kind = 'scheduled'
             AND payload->>'task' = %s AND payload->>'page' = '1'
           ORDER BY created_at DESC, id DESC LIMIT 1""",
        (connection_id, PAGE_TASK),
    )
    cursor = repository["issues_polled_through"]
    run_id = str(uuid4())
    receipt = enqueue_job(
        conn,
        kind="scheduled",
        connection_id=connection_id,
        dedupe_key=f"native-github-poll:{connection_id}:start:{previous['id'] if previous else 'initial'}",
        payload={
            "task": PAGE_TASK,
            "connection_id": str(connection_id),
            "run_id": run_id,
            "page": 1,
            "started_at": repository["started_at"].isoformat(),
            "since": (cursor - CURSOR_OVERLAP).isoformat() if cursor and not full else None,
        },
    )
    if not receipt.inserted:
        run_id = conn.execute(
            "SELECT payload->>'run_id' FROM ops.jobs WHERE id=%s", (receipt.id,)
        ).fetchone()[0]
    return {"run_id": run_id, "job_id": receipt.id, "queued": receipt.inserted}


def schedule_github_polls(pool) -> None:
    """Queue repository reconciliations; successful cursors only move after a complete scan."""
    with pool.connection() as conn:
        due = rows(
            conn,
            """SELECT c.id FROM integration.connections c
               WHERE c.provider='github' AND c.state='active'
                 AND c.sync_config->'poll_enabled' = 'true'::jsonb
                 AND (c.issues_polled_through IS NULL
                      OR c.issues_polled_through <= now() - %s)
                 AND NOT EXISTS (
                    SELECT FROM ops.jobs j WHERE j.connection_id=c.id AND j.kind='scheduled'
                     AND j.payload->>'task'=%s
                     AND (j.state IN ('running','pending')
                          OR (j.state='dead' AND j.completed_at > now() - %s))
                 )
               ORDER BY c.issues_polled_through NULLS FIRST, c.id LIMIT 50""",
            (POLL_INTERVAL, PAGE_TASK, POLL_INTERVAL),
        )
        for candidate in due:
            repository = _poll_repository(conn, candidate["id"])
            if repository and repository["poll_enabled"]:
                _start(conn, repository)


def native_github_poll_router(settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v2/integrations/github/connections", tags=["Relational GitHub"])

    @router.post("/{connection_id}/sync", status_code=202)
    def sync(connection_id: UUID, request: Request, payload: SyncRequest | None = None):
        def schedule(conn, actor):
            _connection_project(conn, actor, connection_id)
            if (
                not (app_configured(settings) or bool(settings.github_token))
                or getattr(request.app.state, "object_storage", None) is None
            ):
                raise HTTPException(503, "GitHub polling requires a server token and private S3")
            repository = required(_poll_repository(conn, connection_id), "GitHub repository")
            if not repository["poll_enabled"]:
                raise HTTPException(409, "GitHub polling is disabled for this connection")
            return _start(conn, repository, full=bool(payload and payload.full))

        return secured(request, "integration.manage", schedule, role="ADMIN")

    @router.get("/{connection_id}/sync/{run_id}")
    def status(connection_id: UUID, run_id: UUID, request: Request):
        def list_pages(conn, actor):
            _connection_project(conn, actor, connection_id)
            result = required(
                row(
                    conn,
                    """
                    SELECT count(*) AS pages, min(created_at) AS started_at,
                      count(*) FILTER (WHERE state='succeeded') AS completed_pages,
                      CASE WHEN bool_or(state='dead') THEN 'dead'
                           WHEN bool_or(state='running') THEN 'running'
                           WHEN bool_or(state='pending') THEN 'pending'
                           ELSE 'succeeded' END AS state,
                      max(last_error) FILTER (WHERE state='dead') AS error
                    FROM ops.jobs WHERE connection_id = %s AND kind = 'scheduled'
                        AND payload->>'task' = %s AND payload->>'run_id' = %s
                    HAVING count(*) > 0
                    """,
                    (connection_id, PAGE_TASK, str(run_id)),
                ),
                "GitHub sync run",
            )
            return {"run_id": run_id, **result}

        return secured(request, "integration.manage", list_pages, role="ADMIN")

    return router


def _retry_delay(response: httpx.Response) -> float | None:
    retry = response.headers.get("retry-after")
    reset = response.headers.get("x-ratelimit-reset")
    if retry and retry.isascii() and retry.isdigit() and len(retry) <= 8:
        return float(retry)
    if reset and reset.isascii() and reset.isdigit() and len(reset) <= 11:
        return max(0, int(reset) - datetime.now(UTC).timestamp()) + 1
    return None


def _check_response(response: httpx.Response) -> None:
    status = response.status_code
    if status == 200:
        return
    limited = (
        "retry-after" in response.headers or response.headers.get("x-ratelimit-remaining") == "0"
    )
    if status == 429 or (status == 403 and limited):
        raise RetryableJobError(_retry_delay(response) or 60)
    if status == 403:
        # GitHub secondary limiting can return 403 without either rate-limit header.
        for prefix in response.iter_bytes(chunk_size=4096):
            if b"rate limit" in prefix.lower():
                raise RetryableJobError(60)
            break
    if status in {408, 409, 425} or status >= 500:
        raise RetryableJobError(_retry_delay(response))
    if status == 401:
        raise PermanentJobError("GITHUB_POLL_CREDENTIAL_REJECTED")
    if status in {403, 404}:
        raise PermanentJobError("GITHUB_POLL_REPOSITORY_UNAVAILABLE")
    raise PermanentJobError("GITHUB_POLL_API_REJECTED")


def _download(client: httpx.Client, path, params=None) -> tuple[bytes, bool]:
    try:
        with client.stream("GET", path, params=params, follow_redirects=False) as response:
            _check_response(response)
            content = bytearray()
            for chunk in response.iter_bytes(chunk_size=64 * 1024):
                if len(content) + len(chunk) > MAX_BODY:
                    raise PermanentJobError("GITHUB_POLL_PAGE_TOO_LARGE")
                content.extend(chunk)
            return bytes(content), "next" in response.links
    except httpx.RequestError as exc:
        raise RetryableJobError() from exc


def _verify_repository(client: httpx.Client, path: str, repository) -> None:
    raw, _ = _download(client, path)
    try:
        identity = json.loads(raw)
        if (
            not isinstance(identity, dict)
            or type(identity.get("id")) is not int
            or str(identity["id"]) != repository["external_id"]
            or not isinstance(identity.get("full_name"), str)
            or identity["full_name"].casefold() != repository["full_name"].casefold()
        ):
            raise PermanentJobError("GITHUB_POLL_REPOSITORY_CHANGED")
    except (ValueError, RecursionError) as exc:
        raise PermanentJobError("GITHUB_POLL_REPOSITORY_INVALID") from exc


def _download_page(client: httpx.Client, repository, payload) -> tuple[bytes, bool]:
    name = repository["full_name"]
    if (
        not isinstance(name, str)
        or not FULL_NAME.fullmatch(name)
        or name.split("/")[-1] in {".", ".."}
    ):
        raise PermanentJobError("GITHUB_POLL_REPOSITORY_INVALID")
    path = f"/repos/{name}"
    # Always derive the endpoint from the verified repository. Never follow a response's Link URL.
    _verify_repository(client, path, repository)
    params = {
        "state": "all",
        "sort": "created",
        "direction": "asc",
        "per_page": PAGE_SIZE,
        "page": payload["page"],
    }
    if payload["since"]:
        params["since"] = (
            datetime.fromisoformat(payload["since"])
            .astimezone(UTC)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
    result = _download(client, f"{path}/issues", params)
    _verify_repository(client, path, repository)
    return result


def _issues(raw: bytes, repository) -> list[GitHubIssue]:
    try:
        items = json.loads(raw)
        if not isinstance(items, list) or len(items) > PAGE_SIZE:
            raise ValueError
        expected_url = f"https://api.github.com/repos/{repository['full_name']}".casefold()
        result = []
        for item in items:
            if (
                not isinstance(item, dict)
                or str(item.get("repository_url", "")).casefold() != expected_url
            ):
                raise ValueError
            if "pull_request" not in item:
                result.append(GitHubIssue.model_validate(item))
        return result
    except (ValueError, RecursionError, ValidationError) as exc:
        raise PermanentJobError("GITHUB_POLL_PAGE_INVALID") from exc


def _stored_page(storage, reference) -> bytes:
    raw = storage.read(reference)
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            content = stream.read(MAX_BODY + 1)
        if len(content) > MAX_BODY:
            raise PermanentJobError("GITHUB_POLL_PAGE_TOO_LARGE")
        return content
    except (OSError, EOFError) as exc:
        raise PermanentJobError("GITHUB_POLL_ARCHIVE_INVALID") from exc


def _poll_payload(job: ClaimedJob) -> tuple[dict, UUID]:
    payload = job.payload.copy()
    try:
        connection_id = UUID(payload["connection_id"])
        UUID(payload["run_id"])
        datetime.fromisoformat(payload["started_at"]).astimezone(UTC)
        if payload["since"]:
            datetime.fromisoformat(payload["since"]).astimezone(UTC)
        if type(payload["page"]) is not int or not 1 <= payload["page"] <= MAX_PAGES:
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise PermanentJobError("GITHUB_POLL_JOB_INVALID") from exc
    return payload, connection_id


def _verify_lease(conn, job: ClaimedJob, connection_id: UUID) -> None:
    current = conn.execute(
        """
        SELECT 1 FROM ops.jobs
        WHERE id=%s AND connection_id=%s AND kind='scheduled'
          AND state='running' AND lease_token=%s AND lease_until > clock_timestamp()
        """,
        (job.id, connection_id, job.lease_token),
    ).fetchone()
    if current is None:
        raise RetryableJobError()


def poll_github_page(
    pool, storage: S3Storage, job: ClaimedJob, token: str, *, client: httpx.Client | None = None
) -> None:
    """Fetch one bounded page, resume an archived page on retry, and lease-fence its commit."""
    payload, connection_id = _poll_payload(job)
    if payload.get("page_committed"):
        return
    with pool.connection() as conn:
        _verify_lease(conn, job, connection_id)
        repository = _poll_repository(conn, connection_id)
    if repository is None:
        raise PermanentJobError("GITHUB_POLL_REPOSITORY_UNAVAILABLE")
    if not repository["poll_enabled"]:
        raise PermanentJobError("GITHUB_POLL_DISABLED")
    if payload.get("raw_object"):
        raw = _stored_page(storage, payload["raw_object"])
        issues = _issues(raw, repository)
    else:
        if not token:
            raise PermanentJobError("GITHUB_POLL_CREDENTIAL_UNAVAILABLE")
        if client is None:
            with _client(token) as live_client:
                raw, has_next = _download_page(live_client, repository, payload)
        else:
            raw, has_next = _download_page(client, repository, payload)
        issues = _issues(raw, repository)
        archived_on = datetime.fromisoformat(payload["started_at"]).astimezone(UTC).date()
        digest = sha256(raw).hexdigest()
        key = (
            f"raw/github/{connection_id}/{archived_on}/{payload['run_id']}"
            f"/{payload['page']}-{digest}.json.gz"
        )
        payload["raw_object"] = storage.archive_json(key, raw)
        payload["has_next"] = has_next
        with pool.connection() as conn:
            if not checkpoint_job(conn, job, payload):
                raise RetryableJobError()
    if payload["has_next"] and payload["page"] == MAX_PAGES:
        raise PermanentJobError("GITHUB_POLL_PAGE_LIMIT")

    with pool.connection() as conn:
        if not checkpoint_job(conn, job, payload):
            raise RetryableJobError()
        try:
            linked = _repository(conn, connection_id, int(repository["external_id"]), lock=True)
        except HTTPException as exc:
            raise PermanentJobError("GITHUB_POLL_REPOSITORY_UNAVAILABLE") from exc
        if linked["sync_config"].get("poll_enabled") is not True:
            raise PermanentJobError("GITHUB_POLL_DISABLED")
        if linked["full_name"] != repository["full_name"]:
            raise PermanentJobError("GITHUB_POLL_REPOSITORY_CHANGED")
        for issue in issues:
            applied = apply_github_issue(conn, linked, issue, payload["raw_object"])
            from .canonical_github_sync import _upsert_item, _upsert_repository

            _upsert_repository(conn, {
                "id": int(repository["external_id"]), "fullName": repository["full_name"],
                "private": None, "hasIssues": None, "url": None,
            })
            canonical_id = _upsert_item(conn, int(repository["external_id"]),
                                        issue.model_dump(mode="json"), "issues")
            if applied.get("item_id"):
                conn.execute(
                    """UPDATE work.work_items SET github_item_id=%s
                       WHERE id=%s AND github_item_id IS NULL""",
                    (canonical_id, applied["item_id"]),
                )
        if payload["has_next"]:
            next_payload = {
                key: payload[key]
                for key in ("task", "connection_id", "run_id", "started_at", "since")
            }
            next_payload["page"] = payload["page"] + 1
            enqueue_job(
                conn,
                kind="scheduled",
                connection_id=connection_id,
                parent_id=job.id,
                dedupe_key=f"native-github-poll:{connection_id}:{payload['run_id']}:{next_payload['page']}",
                payload=next_payload,
            )
        else:
            conn.execute(
                """
                UPDATE integration.connections
                SET issues_polled_through = greatest(issues_polled_through, %s),
                    last_success_at = transaction_timestamp()
                WHERE id = %s
                """,
                (datetime.fromisoformat(payload["started_at"]), connection_id),
            )
        payload["page_committed"] = True
        # The queue lease is currently live by wall-clock time, even after a large normalization batch.
        _verify_lease(conn, job, connection_id)
        if not checkpoint_job(conn, job, payload):
            raise RetryableJobError()
