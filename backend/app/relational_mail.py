"""Transactional email outbox backed by the leased job queue."""

from .job_queue import ClaimedJob, PermanentJobError, enqueue_job
from .mail import InvalidMailMessage, send_mail


def enqueue_email(conn, *, recipient, subject, text_body, dedup_key, html_body=None):
    return enqueue_job(
        conn,
        kind="delivery",
        dedupe_key=f"email:{dedup_key}",
        payload={
            "recipient": recipient,
            "subject": subject,
            "text_body": text_body,
            "html_body": html_body,
        },
    )


def deliver_email(settings, job: ClaimedJob) -> None:
    try:
        send_mail(
            settings,
            **job.payload,
            message_id=f"<{job.id}@acuityflow>",
        )
    except InvalidMailMessage:
        raise PermanentJobError("INVALID_EMAIL_MESSAGE") from None
