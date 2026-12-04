"""Expire short-lived credentials and delete expired generated exports."""

from datetime import datetime
from pathlib import Path

from .audit_service import append_audit


def run_retention(
    store,
    current: datetime,
    exports_dir: Path,
    organisation_id: str | None = None,
    actor_id: str = "SYSTEM",
) -> dict:
    counts = {"sessions": 0, "resetTokens": 0, "invitations": 0, "exports": 0, "filesDeleted": 0}
    expired_files = []
    by_organisation = {}
    with store.transaction() as tables:
        for row in tables["auth_sessions"]:
            if organisation_id and row["organisation_id"] != organisation_id:
                continue
            if datetime.fromisoformat(row["expires_at"]) <= current and row.get("token_digest"):
                row["token_digest"] = None
                row["csrf_digest"] = None
                row["revoked_at"] = row.get("revoked_at") or current.isoformat()
                counts["sessions"] += 1
                by_organisation[row["organisation_id"]] = True
        for row in tables["password_reset_tokens"]:
            if organisation_id and row["organisation_id"] != organisation_id:
                continue
            if row["state"] == "ISSUED" and datetime.fromisoformat(row["expires_at"]) <= current:
                row["state"] = "EXPIRED"
                row["token_digest"] = None
                counts["resetTokens"] += 1
                by_organisation[row["organisation_id"]] = True
        for row in tables["invitations"]:
            if organisation_id and row["organisation_id"] != organisation_id:
                continue
            if row["state"] == "ISSUED" and datetime.fromisoformat(row["expires_at"]) <= current:
                row["state"] = "EXPIRED"
                row["token_hash"] = None
                counts["invitations"] += 1
                by_organisation[row["organisation_id"]] = True
        for row in tables["export_jobs"]:
            if organisation_id and row["organisation_id"] != organisation_id:
                continue
            if datetime.fromisoformat(row["expires_at"]) <= current:
                if row["status"] != "EXPIRED":
                    row["status"] = "EXPIRED"
                    counts["exports"] += 1
                    by_organisation[row["organisation_id"]] = True
                expired_files.append(row["filename"])
        for org_id in by_organisation:
            append_audit(
                tables,
                org_id,
                actor_id,
                "RETENTION_SWEEP",
                "organisation",
                org_id,
                after={key: value for key, value in counts.items() if key != "filesDeleted"},
                occurred_at=current,
            )
    root = exports_dir.resolve()
    for filename in expired_files:
        target = (root / filename).resolve()
        if (
            target.parent == root
            and target.suffix in {".pdf", ".docx", ".xlsx"}
            and target.is_file()
        ):
            target.unlink()
            counts["filesDeleted"] += 1
    return counts
