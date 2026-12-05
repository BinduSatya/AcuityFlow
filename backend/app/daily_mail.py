"""Templates for work check-ins and recipient-scoped project reports."""

from dataclasses import dataclass
from datetime import date
from html import escape


@dataclass(frozen=True)
class DailyEmail:
    subject: str
    text_body: str
    html_body: str


def _message(subject: str, paragraphs: list[str], link: str, link_label: str) -> DailyEmail:
    clean_subject = " ".join(subject.split())
    html = "".join(f"<p>{escape(paragraph)}</p>" for paragraph in paragraphs)
    return DailyEmail(
        clean_subject,
        "\n\n".join([*paragraphs, f"{link_label}: {link}"]),
        f'<h1>{escape(clean_subject)}</h1>{html}<p><a href="{escape(link, quote=True)}">'
        f"{escape(link_label)}</a></p>",
    )


def checkin_email(project: str, day: date, url: str) -> DailyEmail:
    return _message(
        f"Daily check-in · {project}",
        [
            f"Please submit your check-in for {project} on {day:%d %b %Y}.",
            "Include work you completed, any blockers and what you plan to work on next.",
        ],
        url,
        "Open AcuityFlow work entries",
    )


def report_email(
    project: str,
    day: date,
    url: str,
    *,
    project_scope: bool,
    completed: int,
    open_items: int,
    blocked: int,
    checkin_state: str,
) -> DailyEmail:
    scope = "Project tickets" if project_scope else "Your assigned tickets"
    return _message(
        f"Daily report · {project}",
        [
            f"{scope} for {day:%d %b %Y}",
            f"Completed today: {completed}. Still open: {open_items}. Blocked: {blocked}.",
            f"Your check-in: {checkin_state}.",
            "Counts reflect the ticket and check-in records available in AcuityFlow.",
        ],
        url,
        "Open AcuityFlow",
    )


def incomplete_email(
    project: str, day: date, url: str, tickets: list[tuple[str, str, str | None]]
) -> DailyEmail:
    subject = " ".join(f"Your incomplete tickets · {project}".split())
    summary = f"You have {len(tickets)} incomplete tickets for {project} on {day:%d %b %Y}."
    text_items = []
    html_items = []
    for title, status, link in tickets:
        label = f"{title} ({status})"
        if link:
            text_items.append(f"- {label}: {link}")
            html_items.append(f'<li><a href="{escape(link, quote=True)}">{escape(label)}</a></li>')
        else:
            text_items.append(f"- {label}")
            html_items.append(f"<li>{escape(label)}</li>")
    return DailyEmail(
        subject,
        f"{summary}\n\n" + "\n".join(text_items) + f"\n\nOpen My Work: {url}",
        f"<h1>{escape(subject)}</h1><p>{escape(summary)}</p>"
        f'<ul>{"".join(html_items)}</ul><p><a href="{escape(url, quote=True)}">Open My Work</a></p>',
    )
