"""Expire short-lived credentials and delete expired generated exports."""

from datetime import datetime
from pathlib import Path

from .audit_service import append_audit
from .object_storage import S3Storage, find_local_file, object_reference, require_s3


def run_retention(
    store,
    current: datetime,
    exports_dir: Path,
    organisation_id: str | None = None,
    actor_id: str = "SYSTEM",
    *,
    object_storage: S3Storage | None = None,
) -> dict:
    counts = {"sessions": 0, "resetTokens": 0, "invitations": 0, "exports": 0, "filesDeleted": 0}
    expired_files = []
    expired_objects = []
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
                reference = object_reference(tables, row["id"])
                if reference is None:
                    expired_files.append(row["filename"])
                elif "deleted_at" not in reference:
                    expired_objects.append(reference)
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
    for filename in expired_files:
        target = find_local_file(exports_dir, filename, {".pdf", ".docx", ".xlsx"})
        if target is None:
            continue
        try:
            target.unlink()
        except FileNotFoundError:
            continue
        counts["filesDeleted"] += 1
    for reference in expired_objects:
        require_s3(object_storage).delete(reference["object"])
        with store.transaction() as tables:
            persisted = object_reference(tables, reference["id"])
            if persisted and "deleted_at" not in persisted:
                persisted["deleted_at"] = current.isoformat()
                counts["filesDeleted"] += 1
    return counts
