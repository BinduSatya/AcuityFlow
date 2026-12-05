"""Email previews and delivery for the standalone daily activity jobs."""

import logging
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from .config import Settings
from .daily_mail import DailyEmail
from .mail import MailDeliveryError, mail_enabled, send_mail
from .store import Store

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


def record_daily_email(
    tables: dict,
    settings: Settings,
    notification_id: str | None,
    organisation_id: str,
    employee_id: str,
    message: DailyEmail,
) -> None:
    account_ids = {
        member["user_id"]
        for member in tables["memberships"]
        if member["employee_id"] == employee_id
        and member["organisation_id"] == organisation_id
        and member["status"] == "ACTIVE"
    }
    recipient = next(
        (
            account["email"]
            for account in tables["users"]
            if account["id"] in account_ids
            and account["status"] == "ACTIVE"
            and account.get("verified_at")
        ),
        None,
    )
    tables["delivery_attempts"].append(
        {
            "id": str(uuid4()),
            "organisation_id": organisation_id,
            "notification_id": notification_id,
            "channel": "EMAIL",
            "recipient": recipient,
            **asdict(message),
            "status": "PENDING" if recipient and mail_enabled(settings) else "PREVIEW",
            "attempts": 0,
            "response_id": None,
            "next_retry": None,
        }
    )


def deliver_daily_emails(
    store: Store, settings: Settings, organisation_id: str | None = None
) -> None:
    if not mail_enabled(settings):
        return
    now = datetime.now(UTC)
    pending = [
        attempt["id"]
        for attempt in store.snapshot()["tables"]["delivery_attempts"]
        if _due(attempt, now, organisation_id)
    ]
    for attempt_id in pending:
        with store.transaction() as tables:
            attempt = next(
                (item for item in tables["delivery_attempts"] if item["id"] == attempt_id), None
            )
            if attempt is None or not _due(attempt, now, organisation_id):
                continue
            attempt["attempts"] += 1
            try:
                send_mail(
                    settings,
                    recipient=attempt["recipient"],
                    subject=attempt["subject"],
                    text_body=attempt["text_body"],
                    html_body=attempt["html_body"],
                    message_id=f"<{attempt_id}@acuityflow>",
                )
            except MailDeliveryError:
                logger.warning(
                    "Daily email %s failed on attempt %s", attempt_id, attempt["attempts"]
                )
                if attempt["attempts"] >= MAX_ATTEMPTS:
                    attempt["status"] = "FAILED"
                    attempt["next_retry"] = None
                else:
                    attempt["next_retry"] = (
                        now + timedelta(seconds=60 * 2 ** (attempt["attempts"] - 1))
                    ).isoformat()
            else:
                attempt["status"] = "DELIVERED"
                attempt["next_retry"] = None


def _due(attempt: dict, when: datetime, organisation_id: str | None) -> bool:
    return (
        attempt["channel"] == "EMAIL"
        and (organisation_id is None or attempt["organisation_id"] == organisation_id)
        and attempt["status"] == "PENDING"
        and (attempt["next_retry"] is None or datetime.fromisoformat(attempt["next_retry"]) <= when)
    )
