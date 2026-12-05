"""Email templates for review assignments, deadlines, and publications."""

from .mail import mail_enabled
from .relational_mail import enqueue_email
from .relational_work import rows


def enqueue_cycle_emails(conn, settings, cycle):
    if not mail_enabled(settings):
        return
    recipients = rows(
        conn,
        """
        SELECT u.id, u.email, a.assignment
        FROM (
            SELECT employee_id AS user_id, 'self review' AS assignment
            FROM review.reviews WHERE cycle_id = %s
            UNION
            SELECT f.assignee_id, 'manager feedback'
            FROM review.review_submissions f
            JOIN review.reviews r ON r.id = f.review_id
            WHERE r.cycle_id = %s AND f.kind = 'feedback'
        ) a
        JOIN people.users u ON u.id = a.user_id AND u.status = 'active'
        """,
        (cycle["id"], cycle["id"]),
    )
    url = settings.frontend_origin.rstrip("/") + "/#/reviews"
    for recipient in recipients:
        assignment = recipient["assignment"]
        enqueue_email(
            conn,
            recipient=recipient["email"],
            subject="New AcuityFlow review assignment",
            text_body=(
                f"Your assignment for {cycle['name']}: {assignment}.\n\n"
                f"Review period: {cycle['period_start']} to {cycle['period_end']}\n"
                f"Deadline: {cycle['deadline'].isoformat()}\n\n"
                f"Sign in to see your assignments: {url}"
            ),
            dedup_key=f"review-cycle:{cycle['id']}:{recipient['id']}:{assignment}",
        )


def enqueue_publication_email(conn, settings, review, publication):
    if not mail_enabled(settings):
        return
    for recipient in rows(
        conn,
        "SELECT email FROM people.users WHERE id = %s AND status = 'active'",
        (review["employee_id"],),
    ):
        url = settings.frontend_origin.rstrip("/") + "/#/reviews"
        enqueue_email(
            conn,
            recipient=recipient["email"],
            subject="Your AcuityFlow review is available",
            text_body=(
                f"Your review has been published. Sign in to read and acknowledge it.\n\n{url}"
            ),
            dedup_key=f"review-publication:{publication['id']}",
        )
