"""Run durable PostgreSQL jobs in a supervised process."""

import asyncio
import logging
import re
import signal
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from .config import Settings
from .github_app_service import app_configured, resolve_github_token
from .retention_service import run_retention
from .scheduler_service import run_due
from .store import Store

if TYPE_CHECKING:
    from .job_queue import ClaimedJob, JobQueue

logger = logging.getLogger(__name__)
Handler = Callable[["ClaimedJob"], object]


async def _wait(stopped: asyncio.Event, seconds: float) -> None:
    try:
        await asyncio.wait_for(stopped.wait(), timeout=seconds)
    except TimeoutError:
        pass


async def run_scheduler(
    store: Store, config: Settings, stopped: asyncio.Event, *, object_storage=None
) -> None:
    """Keep the in-process scheduler for standalone local development."""
    while not stopped.is_set():
        try:
            await asyncio.to_thread(run_due, store, config.business_now(), settings=config)
            await asyncio.to_thread(
                run_retention,
                store,
                datetime.now(UTC),
                config.absolute(config.exports_dir),
                object_storage=object_storage,
            )
        except Exception:
            logger.exception("Scheduler iteration failed")
        await _wait(stopped, config.scheduler_interval_seconds)


async def _renew_while_running(
    queue: "JobQueue", job: "ClaimedJob", finished: asyncio.Event
) -> None:
    while not finished.is_set():
        await _wait(finished, queue.lease_seconds / 3)
        if finished.is_set():
            return
        try:
            if not await asyncio.to_thread(queue.renew, job):
                logger.warning("Job %s lost its lease during processing", job.id)
                return
        except Exception as exc:
            logger.warning("Could not renew job %s (%s)", job.id, type(exc).__name__)


async def _execute_job(queue: "JobQueue", job: "ClaimedJob", handler: Handler) -> None:
    from .job_queue import PermanentJobError, RetryableJobError

    finished = asyncio.Event()
    heartbeat = asyncio.create_task(_renew_while_running(queue, job, finished))
    try:
        try:
            await asyncio.to_thread(handler, job)
        except PermanentJobError as exc:
            code = str(exc)
            if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", code):
                code = "INVALID_JOB"
            settled = await asyncio.to_thread(queue.fail, job, code, permanent=True)
            logger.warning("Job %s failed permanently (%s)", job.id, code)
        except Exception as exc:
            retry_after = exc.retry_after_seconds if isinstance(exc, RetryableJobError) else None
            settled = await asyncio.to_thread(
                queue.fail, job, "PROCESSING_ERROR", retry_after_seconds=retry_after
            )
            logger.warning(
                "Job %s attempt %s failed (%s)", job.id, job.attempts, type(exc).__name__
            )
        else:
            settled = await asyncio.to_thread(queue.succeed, job)
            if settled:
                logger.info("Job %s (%s) succeeded", job.id, job.kind)
        if not settled:
            logger.warning("Job %s could not be finalized because its lease was lost", job.id)
    finally:
        finished.set()
        await heartbeat


async def run_queue(
    queue: "JobQueue",
    *,
    handlers: dict[str, Handler],
    schedule: tuple[str, ...],
    interval_seconds: int,
    stopped: asyncio.Event,
) -> None:
    """Dispatch only supported kinds. Let an in-flight handler finish on shutdown."""
    loop = asyncio.get_running_loop()
    enqueue_after = 0.0
    idle_seconds = 2
    while not stopped.is_set():
        try:
            if loop.time() >= enqueue_after and schedule:
                await asyncio.to_thread(queue.enqueue_scheduled, schedule, interval_seconds)
                enqueue_after = loop.time() + 5
            exhausted = await asyncio.to_thread(queue.sweep_exhausted)
            if exhausted:
                logger.warning("Moved %d exhausted jobs to dead state", exhausted)
            if stopped.is_set():
                return
            job = await asyncio.to_thread(queue.claim, tuple(handlers))
            if job:
                await _execute_job(queue, job, handlers[job.kind])
                idle_seconds = 2
                continue
        except Exception as exc:
            logger.warning("Worker queue iteration failed (%s)", type(exc).__name__)
        await _wait(stopped, idle_seconds)
        idle_seconds = min(idle_seconds + 1, 5)


async def main() -> None:
    from .google_chat import send_google_chat_notifications
    from .job_queue import JobQueue, PermanentJobError, checkpoint_job
    from .mail import mail_enabled
    from .native_sprint_snapshots import capture_daily_sprint_snapshots
    from .object_storage import build_s3_storage
    from .postgres_store import PostgresStore
    from .relational_notifications import send_due_checkin_reminders, send_due_daily_reports

    config = Settings()
    config.validate_deployment()
    if not config.database_url:
        raise RuntimeError("Set DATABASE_URL before starting the standalone worker")

    logging.basicConfig(level=logging.INFO)
    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stopped.set)

    object_storage = build_s3_storage(config)
    github_sync_enabled = object_storage is not None and (
        app_configured(config) or bool(config.github_token)
    )
    with PostgresStore(config.database_url) as store:

        def scheduled(job: "ClaimedJob") -> None:
            match job.payload.get("task"):
                case "checkins_reports":
                    run_due(store, config.business_now(), settings=config)
                case "native_checkin_reminders":
                    with store.pool.connection() as connection:
                        if checkpoint_job(connection, job, job.payload):
                            now = datetime.now(UTC)
                            capture_daily_sprint_snapshots(connection, now)
                            send_due_checkin_reminders(connection, now, settings=config)
                            send_due_daily_reports(connection, now, settings=config)
                            from .review_reminders import send_due_review_reminders

                            send_due_review_reminders(connection, now)
                            from .sprint_delivery import enqueue_sprint_summaries

                            enqueue_sprint_summaries(connection, now, config)
                case "native_google_chat" if config.google_chat_enabled or mail_enabled(config):
                    send_google_chat_notifications(store.pool, config)
                case "native_google_chat":
                    return
                case "native_github_poll_due" if github_sync_enabled:
                    from .relational_github_poll import schedule_github_polls

                    schedule_github_polls(store.pool)
                case "native_github_poll_page" if github_sync_enabled:
                    from .relational_github_poll import poll_github_page

                    poll_github_page(store.pool, object_storage, job, resolve_github_token(config))
                case "canonical_github_sync":
                    from .canonical_github_sync import run_sync

                    run_sync(store.pool, config, job)
                case "native_github_poll_due" | "native_github_poll_page":
                    from .job_queue import RetryableJobError

                    raise RetryableJobError(retry_after_seconds=300)
                case "retention":
                    run_retention(
                        store,
                        datetime.now(UTC),
                        config.absolute(config.exports_dir),
                        object_storage=object_storage,
                    )
                case _:
                    raise PermanentJobError("UNKNOWN_SCHEDULED_TASK")

        handlers = {"scheduled": scheduled}
        if mail_enabled(config) or config.sprint_teams_webhooks:
            from .sprint_delivery import deliver_notification

            handlers["delivery"] = lambda job: deliver_notification(config, job)
        if object_storage is not None:

            def webhook(job: "ClaimedJob") -> None:
                if job.payload.get("schema") == "relational":
                    from .relational_github import apply_github_webhook

                    apply_github_webhook(store.pool, object_storage, job)
                else:
                    from .github_service import process_queued_webhook

                    process_queued_webhook(store, object_storage, job.payload)

            handlers["webhook"] = webhook

        if github_sync_enabled:
            from .relational_github_outbound import apply_github_outbound

            def outbound(job: "ClaimedJob") -> None:
                apply_github_outbound(store.pool, object_storage, job, resolve_github_token(config))

            handlers["outbound"] = outbound

        logger.info("Durable job worker started")
        schedule = ("native_checkin_reminders",)
        if config.google_chat_enabled or mail_enabled(config):
            schedule += ("native_google_chat",)
        if github_sync_enabled:
            schedule += ("native_github_poll_due",)
        if config.legacy_api_enabled:
            schedule += ("checkins_reports", "retention")
        await run_queue(
            JobQueue(store.pool),
            handlers=handlers,
            schedule=schedule,
            interval_seconds=config.scheduler_interval_seconds,
            stopped=stopped,
        )


if __name__ == "__main__":
    asyncio.run(main())
