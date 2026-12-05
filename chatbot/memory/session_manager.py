"""Persist conversation ownership outside the browser and validate every lookup."""
import sqlite3
import json
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException


DB_PATH = Path(__file__).resolve().parents[1] / "instance" / "acuityflow_conversations.sqlite3"


def actor_id_for_profile(profile: dict[str, Any]) -> str:
    # The Phase 2 seed is a single demo organisation and has no org_id column on users.
    return f"org-phase2-demo-user-{profile['id']}"


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            conversation_id TEXT PRIMARY KEY,
            actor_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            state_json TEXT NOT NULL DEFAULT '{}',
            channel TEXT NOT NULL DEFAULT 'agent4'
        )
    """)
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(conversations)")}
    if "state_json" not in columns:
        connection.execute("ALTER TABLE conversations ADD COLUMN state_json TEXT NOT NULL DEFAULT '{}'")
    if "channel" not in columns:
        connection.execute("ALTER TABLE conversations ADD COLUMN channel TEXT NOT NULL DEFAULT 'agent4'")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_conversations_actor_updated ON conversations(actor_id, updated_at DESC)")
    return connection


@contextmanager
def _db():
    connection = _connect()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def create_conversation(actor_id: str, channel: str = "agent4") -> dict[str, str]:
    conversation_id = __import__("uuid").uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    with _db() as connection:
        connection.execute(
            "INSERT INTO conversations(conversation_id, actor_id, created_at, updated_at, state_json, channel) VALUES (?, ?, ?, ?, ?, ?)",
            (conversation_id, actor_id, now, now, json.dumps({
                "active_context": {"project_ids": [], "employee_ids": [], "sprint_ids": [], "ticket_ids": [], "intent": None},
                "previous_agent": None,
                "pending_clarification": None,
                "last_response_source_ids": [],
            }), channel),
        )
    return {"conversation_id": conversation_id, "created_at": now, "updated_at": now}


def validate_session_owner(actor_id: str, conversation_id: str, channel: str | None = None) -> dict[str, str]:
    with _db() as connection:
        row = connection.execute(
            "SELECT conversation_id, actor_id, created_at, updated_at, channel FROM conversations WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
    # Return the same 404 for missing and foreign sessions so IDs cannot be probed.
    if not row or row["actor_id"] != actor_id or (channel and row["channel"] != channel):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return dict(row)


def list_user_conversations(actor_id: str, channel: str = "agent4") -> list[dict[str, str]]:
    with _db() as connection:
        rows = connection.execute(
            "SELECT conversation_id, created_at, updated_at FROM conversations WHERE actor_id = ? AND channel = ? ORDER BY updated_at DESC",
            (actor_id, channel),
        ).fetchall()
    return [dict(row) for row in rows]


def touch_conversation(actor_id: str, conversation_id: str) -> None:
    validate_session_owner(actor_id, conversation_id)
    now = datetime.now(timezone.utc).isoformat()
    with _db() as connection:
        connection.execute(
            "UPDATE conversations SET updated_at = ? WHERE conversation_id = ? AND actor_id = ?",
            (now, conversation_id, actor_id),
        )


def get_conversation_state(actor_id: str, conversation_id: str) -> dict[str, Any]:
    with _db() as connection:
        row = connection.execute(
            "SELECT state_json FROM conversations WHERE conversation_id = ? AND actor_id = ?",
            (conversation_id, actor_id),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return json.loads(row["state_json"] or "{}")


def save_conversation_state(actor_id: str, conversation_id: str, state: dict[str, Any]) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _db() as connection:
        cursor = connection.execute(
            "UPDATE conversations SET state_json = ?, updated_at = ? WHERE conversation_id = ? AND actor_id = ?",
            (json.dumps(state, ensure_ascii=False), now, conversation_id, actor_id),
        )
    if cursor.rowcount != 1:
        raise HTTPException(status_code=404, detail="Conversation not found.")
