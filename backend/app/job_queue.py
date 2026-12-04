"""Transactional enqueue and fenced ownership of jobs in PostgreSQL."""

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from random import uniform
from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool


@dataclass(frozen=True)
class JobReceipt:
    id: UUID
    state: str
    inserted: bool


@dataclass(frozen=True)
class ClaimedJob:
    id: UUID
    kind: str
    payload: dict
    attempts: int
    lease_token: UUID


class PermanentJobError(Exception):
    """A deterministic failure. Pass a short stable reason code, never provider text."""


class RetryableJobError(Exception):
    """Honor a provider Retry-After delay when it exceeds the normal backoff."""

    def __init__(self, retry_after_seconds: float | None = None):
        super().__init__("Retryable job failure")
        self.retry_after_seconds = retry_after_seconds


def enqueue_job(
    connection: Connection,
    *,
    kind: str,
    dedupe_key: str,
    payload: dict,
    next_run_at: datetime | None = None,
    max_attempts: int = 5,
    parent_id: UUID | None = None,
    connection_id: UUID | None = None,
    notification_id: UUID | None = None,
    report_id: UUID | None = None,
) -> JobReceipt:
    """Enqueue in the caller's transaction. A reused key preserves the original job."""
    row = connection.execute(
        """
        INSERT INTO ops.jobs (
            kind, dedupe_key, payload, next_run_at, max_attempts,
            parent_id, connection_id, notification_id, report_id
        )
        VALUES (%s, %s, %s, coalesce(%s, now()), %s, %s, %s, %s, %s)
        ON CONFLICT (dedupe_key) DO NOTHING
        RETURNING id, state
        """,
        (
            kind,
            dedupe_key,
            Jsonb(payload),
            next_run_at,
            max_attempts,
            parent_id,
            connection_id,
            notification_id,
            report_id,
        ),
    ).fetchone()
    if row:
        return JobReceipt(*row, inserted=True)
    row = connection.execute(
        "SELECT id, state FROM ops.jobs WHERE dedupe_key = %s", (dedupe_key,)
    ).fetchone()
    if row is None:
        raise RuntimeError("Conflicting job disappeared before its receipt was read")
    return JobReceipt(*row, inserted=False)


# All worker mutations, including checkpoints, require a live lease. Checking the token
# alone would let an expired worker finalize during the gap before the next claim.
OWNED = "id = %s AND state = 'running' AND lease_token = %s AND lease_until > now()"


def checkpoint_job(connection: Connection, job: ClaimedJob, payload: dict) -> bool:
    """Save a cursor in the caller's transaction, which can also enqueue a child job."""
    row = connection.execute(
        f"""
        UPDATE ops.jobs SET payload = %s, updated_at = now(), version = version + 1
        WHERE {OWNED}
        RETURNING id
        """,
        (Jsonb(payload), job.id, job.lease_token),
    ).fetchone()
    return row is not None


class JobQueue:
    def __init__(self, pool: ConnectionPool, *, lease_seconds: float = 150):
        if not isfinite(lease_seconds) or lease_seconds <= 0:
            raise ValueError("Job lease must be a positive, finite duration")
        self.pool = pool
        self.lease_seconds = lease_seconds

    def enqueue(self, **job) -> JobReceipt:
        with self.pool.connection() as connection:
            return enqueue_job(connection, **job)

    def enqueue_scheduled(self, tasks: tuple[str, ...], interval_seconds: int) -> None:
        """Make one trigger per task and time bucket across all worker processes."""
        with self.pool.connection() as connection:
            connection.execute(
                """
                INSERT INTO ops.jobs (kind, dedupe_key, payload, next_run_at, max_attempts)
                SELECT 'scheduled', 'scheduled:' || task || ':' || bucket,
                       jsonb_build_object('task', task), now(), 5
                FROM unnest(%s::text[]) AS task
                CROSS JOIN (
                    SELECT extract(epoch FROM date_bin(
                        make_interval(secs => %s), now(), 'epoch'::timestamptz
                    ))::bigint AS bucket
                ) AS current_bucket
                ON CONFLICT (dedupe_key) DO NOTHING
                """,
                (list(tasks), interval_seconds),
            )

    def sweep_exhausted(self) -> int:
        with self.pool.connection() as connection:
            result = connection.execute(
                """
                WITH exhausted AS (
                    SELECT id FROM ops.jobs
                    WHERE attempts >= max_attempts
                      AND (state = 'pending' OR (state = 'running' AND lease_until <= now()))
                    ORDER BY next_run_at, id
                    FOR UPDATE SKIP LOCKED LIMIT 100
                )
                UPDATE ops.jobs AS job
                SET state = 'dead', lease_until = NULL, lease_token = NULL,
                    last_error = coalesce(last_error, 'ATTEMPTS_EXHAUSTED'),
                    completed_at = now(), updated_at = now(), version = version + 1
                FROM exhausted
                WHERE job.id = exhausted.id
                """
            )
            return result.rowcount

    def claim(self, kinds: tuple[str, ...]) -> ClaimedJob | None:
        with self.pool.connection() as connection:
            row = connection.execute(
                """
                WITH picked AS (
                    SELECT id
                    FROM ops.jobs
                    WHERE kind = ANY(%s)
                      AND (state = 'pending' AND next_run_at <= now()
                           OR state = 'running' AND lease_until <= now())
                      AND attempts < max_attempts
                    ORDER BY next_run_at, id
                    FOR UPDATE SKIP LOCKED LIMIT 1
                )
                UPDATE ops.jobs AS job
                SET state = 'running', attempts = attempts + 1, lease_token = gen_random_uuid(),
                    lease_until = now() + make_interval(secs => %s),
                    updated_at = now(), version = version + 1
                FROM picked
                WHERE job.id = picked.id
                RETURNING job.id, job.kind, job.payload, job.attempts, job.lease_token
                """,
                (list(kinds), self.lease_seconds),
            ).fetchone()
            return ClaimedJob(*row) if row else None

    def renew(self, job: ClaimedJob) -> bool:
        return self._update(
            f"""
            UPDATE ops.jobs
            SET lease_until = now() + make_interval(secs => %s),
                updated_at = now(), version = version + 1
            WHERE {OWNED}
            RETURNING id
            """,
            (self.lease_seconds, job.id, job.lease_token),
        )

    def succeed(self, job: ClaimedJob) -> bool:
        return self._update(
            f"""
            UPDATE ops.jobs
            SET state = 'succeeded', lease_until = NULL, lease_token = NULL, last_error = NULL,
                completed_at = now(), updated_at = now(), version = version + 1
            WHERE {OWNED}
            RETURNING id
            """,
            (job.id, job.lease_token),
        )

    def fail(
        self,
        job: ClaimedJob,
        reason: str,
        *,
        permanent: bool = False,
        retry_after_seconds: float | None = None,
    ) -> bool:
        delay = min(300, 2 ** min(job.attempts - 1, 9) * uniform(0.5, 1.5))
        if retry_after_seconds is not None and isfinite(retry_after_seconds):
            delay = max(delay, retry_after_seconds)
        return self._update(
            f"""
            WITH outcome AS (
                SELECT id, (%s OR attempts >= max_attempts) AS exhausted
                FROM ops.jobs WHERE {OWNED}
            )
            UPDATE ops.jobs AS job
            SET state = CASE WHEN exhausted THEN 'dead' ELSE 'pending' END,
                lease_until = NULL, lease_token = NULL, last_error = %s,
                next_run_at = CASE WHEN exhausted THEN job.next_run_at
                                   ELSE now() + make_interval(secs => %s) END,
                completed_at = CASE WHEN exhausted THEN now() END,
                updated_at = now(), version = version + 1
            FROM outcome
            WHERE job.id = outcome.id AND job.lease_token = %s
                  AND job.state = 'running' AND job.lease_until > now()
            RETURNING job.id
            """,
            (permanent, job.id, job.lease_token, reason, delay, job.lease_token),
        )

    def _update(self, query: str, parameters: tuple) -> bool:
        with self.pool.connection() as connection:
            return connection.execute(query, parameters).fetchone() is not None
