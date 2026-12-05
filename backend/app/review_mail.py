"""Email templates for review assignments, deadlines, and publications."""

from .mail import mail_enabled
from .relational_mail import enqueue_email
from .relational_work import rows


def review_url(settings, review_id, publication_id=None):
    url = f"{settings.frontend_origin.rstrip('/')}/#/reviews?review={review_id}"
    if publication_id:
        url += f"&publication={publication_id}"
    return url


def _assignment_email(conn, settings, cycle_name, period, recipient, assignment, dedup_key):
    enqueue_email(
        conn,
        recipient=recipient["email"],
        subject="New AcuityFlow review assignment",
        text_body=(
            f"Your assignment for {cycle_name}: {assignment}.\n\n"
            f"Review period: {period['period_start']} to {period['period_end']}\n"
            f"Deadline: {recipient['deadline'].isoformat()}\n"
            f"Sign in to open your review: {review_url(settings, recipient['review_id'])}"
        ),
        dedup_key=dedup_key,
    )


def enqueue_cycle_emails(conn, settings, cycle):
    if not mail_enabled(settings):
        return
    recipients = rows(
        conn,
        """
        SELECT u.email, a.assignment, a.review_id, a.deadline, a.submission_id
        FROM (
            SELECT employee_id AS user_id, 'self review' AS assignment, id AS review_id,
                   %s::timestamptz AS deadline, NULL::uuid AS submission_id
            FROM review.reviews WHERE cycle_id = %s
            UNION ALL
            SELECT f.assignee_id, 'manager feedback', r.id, coalesce(f.deadline, %s), f.id
            FROM review.review_submissions f
            JOIN review.reviews r ON r.id = f.review_id
            WHERE r.cycle_id = %s AND f.kind = 'feedback'
        ) a
        JOIN people.users u ON u.id = a.user_id AND u.status = 'active'
        """,
        (
            cycle.get("self_deadline") or cycle["deadline"],
            cycle["id"],
            cycle.get("feedback_deadline") or cycle["deadline"],
            cycle["id"],
        ),
    )
    for recipient in recipients:
        _assignment_email(
            conn,
            settings,
            cycle["name"],
            cycle,
            recipient,
            recipient["assignment"],
            f"review-cycle:{recipient['submission_id'] or recipient['review_id']}",
        )


def enqueue_feedback_assignment_email(conn, settings, review, assignment):
    if not mail_enabled(settings):
        return
    for recipient in rows(
        conn,
        "SELECT email FROM people.users WHERE id = %s AND status = 'active'",
        (assignment["assignee_id"],),
    ):
        _assignment_email(
            conn,
            settings,
            review["cycle_name"],
            assignment,
            {**recipient, "review_id": review["id"], "deadline": assignment["deadline"]},
            "manager feedback",
            f"review-feedback:{assignment['id']}:{assignment['version']}",
        )


def enqueue_publication_email(conn, settings, review, publication):
    if not mail_enabled(settings):
        return
    for recipient in rows(
        conn,
        "SELECT email FROM people.users WHERE id = %s AND status = 'active'",
        (review["employee_id"],),
    ):
        url = review_url(settings, review["id"], publication["id"])
        enqueue_email(
            conn,
            recipient=recipient["email"],
            subject="Your AcuityFlow review is available",
            text_body=(
                f"Your review has been published. Sign in to read and acknowledge it.\n\n{url}"
            ),
            dedup_key=f"review-publication:{publication['id']}",
        )
