"""Store and resolve a manager's short-lived choice of employee."""

import re

from fastapi import Request
from psycopg.types.json import Jsonb

from .chat_bedrock import ChatLookup
from .relational_identity_routes import native_pool


class AmbiguousEmployee(Exception):
    def __init__(self, choices: list[tuple[str, str]]) -> None:
        super().__init__("More than one employee matches")
        self.choices = list(dict.fromkeys(choices))


def _prompt(choices: list[tuple[str, str]]) -> str:
    lines = ["I found more than one matching employee. Reply with the number or work email."]
    for number, (name, email) in enumerate(choices, start=1):
        name = " ".join(name.split()).replace("<", "‹").replace(">", "›")
        lines.append(f"{number}. {name} ({email})")
    return "\n".join(lines)


def save_choice(
    request: Request, chat_id: str, email: str, lookup: ChatLookup, match: AmbiguousEmployee
) -> str:
    with native_pool(request).connection() as conn:
        conn.execute("DELETE FROM ops.chat_clarifications WHERE expires_at <= now()")
        conn.execute(
            """
            INSERT INTO ops.chat_clarifications (chat_id, account_email, lookup, choices, expires_at)
            VALUES (%s, %s, %s, %s, now() + interval '10 minutes')
            ON CONFLICT (chat_id) DO UPDATE SET account_email=excluded.account_email,
                lookup=excluded.lookup, choices=excluded.choices, expires_at=excluded.expires_at
            """,
            (chat_id, email, Jsonb(lookup.model_dump()), Jsonb(match.choices)),
        )
    return _prompt(match.choices)


def resolve_choice(
    request: Request, chat_id: str, email: str, text: str
) -> tuple[ChatLookup | None, str]:
    choice = re.fullmatch(r"(?:option )?([1-9][0-9]?)|([^\s@]+@[^\s@]+)", text, re.IGNORECASE)
    if not choice:
        return None, ""
    with native_pool(request).connection() as conn:
        record = conn.execute(
            """
            SELECT lookup, choices FROM ops.chat_clarifications
            WHERE chat_id=%s AND account_email=%s AND expires_at>now() FOR UPDATE
            """,
            (chat_id, email),
        ).fetchone()
        if not record:
            return None, ""
        pending, choices = record
        number, address = choice.groups()
        if number:
            position = int(number) - 1
            selected = choices[position][1] if position < len(choices) else None
        else:
            selected = next(
                (item[1] for item in choices if item[1].lower() == address.lower()), None
            )
        if not selected:
            return None, _prompt(choices)
        conn.execute("DELETE FROM ops.chat_clarifications WHERE chat_id=%s", (chat_id,))
        return ChatLookup.model_validate({**pending, "employee": selected}), ""
