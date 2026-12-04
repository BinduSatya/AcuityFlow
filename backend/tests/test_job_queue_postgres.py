"""Run against an empty, migrated PostgreSQL database owned by the test role."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest


@pytest.fixture
def job_queue():
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")

    from psycopg_pool import ConnectionPool

    from app.job_queue import JobQueue

    with ConnectionPool(dsn, min_size=1, max_size=4) as pool:
        with pool.connection() as connection:
            assert not connection.execute("SELECT EXISTS (SELECT FROM ops.jobs)").fetchone()[0], (
                "Integration tests require an empty disposable job queue"
            )
        yield JobQueue(pool)
        with pool.connection() as connection:
            connection.execute("DELETE FROM ops.jobs")


def test_atomic_enqueue_deduplication_and_parallel_claims(job_queue):
    from app.job_queue import enqueue_job

    with pytest.raises(RuntimeError), job_queue.pool.connection() as connection:
        enqueue_job(connection, kind="ai", dedupe_key="rolled-back", payload={})
        raise RuntimeError("simulate a failed domain transaction")
    assert job_queue.claim(("ai",)) is None

    first = job_queue.enqueue(kind="ai", dedupe_key="only-once", payload={"original": True})
    duplicate = job_queue.enqueue(kind="ai", dedupe_key="only-once", payload={"original": False})
    assert first.inserted and not duplicate.inserted
    assert first.id == duplicate.id
    second = job_queue.enqueue(kind="ai", dedupe_key="different", payload={})

    start = Barrier(2)

    def claim():
        start.wait(timeout=5)
        return job_queue.claim(("ai",))

    with ThreadPoolExecutor(2) as workers:
        left = workers.submit(claim)
        right = workers.submit(claim)
        jobs = {job.id: job for job in (left.result(timeout=10), right.result(timeout=10))}
    assert set(jobs) == {first.id, second.id}
    assert jobs[first.id].payload == {"original": True}
    assert all(job.attempts == 1 for job in jobs.values())
    assert job_queue.claim(("ai",)) is None


def test_stale_worker_cannot_checkpoint_renew_or_complete_and_exhaustion_is_swept(job_queue):
    from app.job_queue import checkpoint_job

    receipt = job_queue.enqueue(kind="delivery", dedupe_key="lease", payload={}, max_attempts=2)
    first = job_queue.claim(("delivery",))
    assert first.id == receipt.id
    assert job_queue.renew(first)

    def expire(lease):
        with job_queue.pool.connection() as connection:
            connection.execute(
                "UPDATE ops.jobs SET lease_until = now() - interval '1 second' WHERE id = %s",
                (lease.id,),
            )

    expire(first)
    assert not job_queue.succeed(first)

    second = job_queue.claim(("delivery",))
    assert first.lease_token != second.lease_token
    assert second.attempts == 2
    assert not job_queue.renew(first)
    assert not job_queue.fail(first, "STALE_ERROR", permanent=True)
    with job_queue.pool.connection() as connection:
        assert not checkpoint_job(connection, first, {"stale": True})
        assert checkpoint_job(connection, second, {"cursor": "p2"})

    expire(second)
    assert job_queue.claim(("delivery",)) is None
    assert job_queue.sweep_exhausted() == 1
    with job_queue.pool.connection() as connection:
        state = connection.execute(
            """
            SELECT state, lease_until, lease_token, payload, completed_at IS NOT NULL
            FROM ops.jobs WHERE id = %s
            """,
            (receipt.id,),
        ).fetchone()
    assert state == ("dead", None, None, {"cursor": "p2"}, True)


def test_provider_retry_delay_and_permanent_failure(job_queue):
    job_queue.enqueue(kind="webhook", dedupe_key="retry", payload={})
    first = job_queue.claim(("webhook",))
    assert job_queue.fail(first, "PROVIDER_RATE_LIMIT", retry_after_seconds=600)
    assert job_queue.claim(("webhook",)) is None
    with job_queue.pool.connection() as connection:
        row = connection.execute(
            "SELECT state, extract(epoch FROM next_run_at - now()) FROM ops.jobs WHERE id = %s",
            (first.id,),
        ).fetchone()
        assert row[0] == "pending"
        assert 598 < row[1] <= 600
        connection.execute("UPDATE ops.jobs SET next_run_at = now() WHERE id = %s", (first.id,))

    second = job_queue.claim(("webhook",))
    assert second.attempts == 2
    assert job_queue.fail(second, "INVALID_PAYLOAD", permanent=True)
    assert job_queue.claim(("webhook",)) is None
    with job_queue.pool.connection() as connection:
        state = connection.execute(
            "SELECT state, last_error FROM ops.jobs WHERE id = %s", (first.id,)
        ).fetchone()
    assert state == ("dead", "INVALID_PAYLOAD")


def test_periodic_schedule_is_deduplicated(job_queue):
    job_queue.enqueue_scheduled(("checkins_reports", "retention"), 86400)
    job_queue.enqueue_scheduled(("checkins_reports", "retention"), 86400)
    selected = [job_queue.claim(("scheduled",)) for _ in range(2)]
    assert {job.payload["task"] for job in selected} == {"checkins_reports", "retention"}
    assert all(job_queue.succeed(job) for job in selected)
    assert job_queue.claim(("scheduled",)) is None


def test_worker_renews_inflight_job_and_stops_claiming_on_shutdown(job_queue):
    from app.job_queue import JobQueue
    from app.worker import run_queue

    queue = JobQueue(job_queue.pool, lease_seconds=1.2)
    receipt = queue.enqueue(kind="ai", dedupe_key="long-job", payload={})

    async def run():
        loop = asyncio.get_running_loop()
        started = asyncio.Event()
        stopped = asyncio.Event()
        release = Event()

        def handler(job):
            assert job.id == receipt.id
            loop.call_soon_threadsafe(started.set)
            assert release.wait(timeout=10)

        worker = asyncio.create_task(
            run_queue(
                queue,
                handlers={"ai": handler},
                schedule=(),
                interval_seconds=60,
                stopped=stopped,
            )
        )
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            await asyncio.sleep(1.5)
            assert await asyncio.to_thread(queue.claim, ("ai",)) is None
            queued = await asyncio.to_thread(
                queue.enqueue, kind="ai", dedupe_key="after-shutdown", payload={}
            )
        finally:
            stopped.set()
            release.set()
            await asyncio.wait_for(worker, timeout=5)
        return queued

    queued = asyncio.run(run())
    with queue.pool.connection() as connection:
        assert dict(connection.execute("SELECT id, state FROM ops.jobs").fetchall()) == {
            receipt.id: "succeeded",
            queued.id: "pending",
        }
