"""Export approved operational AcuityFlow records to the existing KB document contract.

This command only writes local, deterministic Markdown + Bedrock metadata files.
Cloud upload and KB ingestion are deliberately separate review-gated operations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from config import get_settings


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "instance" / "db_knowledge_export"
TEXT_COLUMNS = {
    "people.projects": {"name", "code", "status", "timezone"},
    "work.work_items": {"title", "description", "status", "severity", "priority", "requirements", "acceptance_criteria"},
    "work.work_comments": {"body", "source", "posted_at"},
    "work.sprints": {"name", "state", "start_date", "end_date"},
}
DENIED = re.compile(r"(?i)(password|secret|token|api[_-]?key|credential|private[_-]?key)")


def plain(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    return value


def safe_text(value: Any) -> str:
    text = str(value or "").strip()
    # Do not emit credential-like assignments or private URL credentials.
    text = re.sub(r"(?i)\b(password|token|secret|api[_-]?key)\s*[:=]\s*\S+", r"\1=[REDACTED]", text)
    text = re.sub(r"(?i)(postgres(?:ql)?://)[^/@\s]+:[^/@\s]+@", r"\1[REDACTED]@", text)
    return text


def columns_for(conn, qualified: str) -> set[str]:
    schema, table = qualified.split(".")
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name=%s",
        (schema, table),
    ).fetchall()
    return {r[0] for r in rows}


def select_rows(conn, qualified: str, wanted: set[str], where: str = "", params: tuple = ()) -> list[dict]:
    schema, table = qualified.split(".")
    present = columns_for(conn, qualified)
    selected = sorted((wanted & present) - {c for c in present if DENIED.search(c)})
    if not selected:
        return []
    quoted_columns = ", ".join('"' + c.replace('"', '""') + '"' for c in selected)
    sql = f'SELECT {quoted_columns} FROM "{schema}"."{table}"'
    if where:
        sql += " WHERE " + where
    sql += " ORDER BY 1"
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def document(project_id: str, kind: str, stable_id: str, label: str, body: str, metadata: dict) -> dict:
    text = body.strip() + "\n"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    base = f"knowledge/v1/organisations/org-demo/delivery/projects/{project_id}"
    key = {
        "project": f"{base}/project/project.md",
        "ticket": f"{base}/tickets/{stable_id}/ticket.md",
        "sprint": f"{base}/sprints/{stable_id}/sprint.md",
    }[kind]
    meta = {
        "metadataAttributes": {
            "document_id": f"{kind}-{stable_id}", "project_id": project_id,
            "document_type": kind, "external_key": label, "content_sha256": digest,
            **metadata,
        }
    }
    return {"key": key, "text": text, "metadata": meta, "sha256": digest}


def export(output: Path = OUTPUT) -> dict:
    settings = get_settings()
    if not settings.analytics_database_url:
        raise RuntimeError("Database settings are missing.")
    output.mkdir(parents=True, exist_ok=True)
    for old in output.rglob("*"):
        if old.is_file():
            old.unlink()
    documents = []
    with psycopg.connect(settings.analytics_database_url, connect_timeout=5, row_factory=dict_row,
                         application_name="acuityflow-knowledge-export") as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL statement_timeout='30s'")
        # Explicitly approved business sources; no reviews, auth, integration, ops, or AI memory.
        projects = conn.execute(
            "SELECT id, code, name, status, timezone FROM people.projects ORDER BY id"
        ).fetchall()
        for p in projects:
            pid = str(p["id"])
            documents.append(document(pid, "project", pid, str(p["name"]),
                "\n".join([f"# Project {safe_text(p['name'])}", f"Code: {safe_text(p['code'])}",
                           f"Status: {safe_text(p['status'])}", f"Timezone: {safe_text(p['timezone'])}"]), {}))
            items = conn.execute(
                """SELECT id, title, description, status, severity, priority, requirements,
                          acceptance_criteria, due_date, category_id
                   FROM work.work_items WHERE project_id=%s ORDER BY id""", (p["id"],)
            ).fetchall()
            for item in items:
                iid = str(item["id"])
                assignees = conn.execute(
                    """SELECT DISTINCT u.id AS user_id, u.display_name
                       FROM work.work_assignments a JOIN people.users u ON u.id=a.user_id
                       WHERE a.item_id=%s AND a.valid_to IS NULL ORDER BY u.id""", (item["id"],)
                ).fetchall()
                sprints = conn.execute(
                    """SELECT DISTINCT s.id, s.name FROM work.sprint_items si
                       JOIN work.sprints s ON s.id=si.sprint_id WHERE si.item_id=%s
                       AND si.removed_at IS NULL AND s.project_id=%s ORDER BY s.id""", (item["id"], p["id"])
                ).fetchall()
                comments = conn.execute(
                    """SELECT c.body, c.posted_at, u.display_name FROM work.work_comments c
                       LEFT JOIN people.users u ON u.id=c.author_id WHERE c.item_id=%s ORDER BY c.posted_at,c.id""",
                    (item["id"],),
                ).fetchall()
                lines = [f"# Ticket {iid}: {safe_text(item['title'])}", f"Project: {safe_text(p['name'])} ({pid})",
                         f"Status: {safe_text(item['status'])}", f"Severity: {safe_text(item['severity'])}",
                         f"Priority: {safe_text(item['priority'])}", f"Due date: {plain(item['due_date'])}",
                         f"Description: {safe_text(item['description'])}",
                         f"Requirements: {safe_text(item['requirements'])}",
                         f"Acceptance criteria: {safe_text(item['acceptance_criteria'])}",
                         "Assignees: " + (", ".join(f"{safe_text(a['display_name'])} ({a['user_id']})" for a in assignees) or "Unassigned"),
                         "Sprints: " + (", ".join(safe_text(s["name"]) for s in sprints) or "None recorded")]
                lines.extend(f"Comment ({plain(c['posted_at'])}, {safe_text(c['display_name']) if c['display_name'] else 'unknown author'}): {safe_text(c['body'])}" for c in comments)
                acl = {f"assignee_{str(a['user_id']).replace('-', '_')}": True for a in assignees}
                documents.append(document(pid, "ticket", iid, str(iid), "\n".join(lines),
                    {"ticket_id": iid, "assignee_ids": [str(a["user_id"]) for a in assignees],
                     "sprint_ids": [str(s["id"]) for s in sprints], **acl}))
            sprints = conn.execute("SELECT id,name,state,start_date,end_date FROM work.sprints WHERE project_id=%s ORDER BY id", (p["id"],)).fetchall()
            for s in sprints:
                members = conn.execute(
                    """SELECT wi.id, wi.title, si.entry_kind, si.remaining_minutes
                       FROM work.sprint_items si JOIN work.work_items wi ON wi.id=si.item_id
                       WHERE si.sprint_id=%s AND si.removed_at IS NULL ORDER BY wi.id""", (s["id"],)
                ).fetchall()
                lines = [f"# Sprint {safe_text(s['name'])}", f"Project: {safe_text(p['name'])} ({pid})",
                         f"State: {safe_text(s['state'])}", f"Dates: {plain(s['start_date'])} through {plain(s['end_date'])}"]
                lines.extend(f"Ticket {m['id']}: {safe_text(m['title'])}; {safe_text(m['entry_kind'])}; remaining minutes {m['remaining_minutes']}" for m in members)
                documents.append(document(pid, "sprint", str(s["id"]), str(s["name"]), "\n".join(lines),
                    {"sprint_id": str(s["id"])}))
    seen = set()
    for doc in documents:
        if doc["key"] in seen:
            raise RuntimeError(f"Duplicate stable S3 key: {doc['key']}")
        seen.add(doc["key"])
        folder = output / Path(doc["key"])
        folder.parent.mkdir(parents=True, exist_ok=True)
        folder.write_text(doc["text"], encoding="utf-8")
        Path(str(folder) + ".metadata.json").write_text(json.dumps(doc["metadata"], ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {"source": "acuityflow PostgreSQL", "mode": "read_only_export", "count": len(documents),
                "documents": [{"key": d["key"], "sha256": d["sha256"]} for d in documents],
                "excluded": ["people.auth_tokens", "integration.* secrets/tokens", "review.*", "intelligence.*", "ops.*", "raw attachments", "credentials"]}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"count": len(documents), "output": str(output), "manifest": str(output / "manifest.json")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(json.dumps(export(args.output), indent=2))
