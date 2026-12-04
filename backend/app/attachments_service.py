import hashlib
import io
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

from .reviews_service import assignment_context, form_context
from .services import find

MIME_EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg"}
MAX_BYTES = 2 * 1024 * 1024


def validate_image(content: bytes, media_type: str) -> str:
    extension = MIME_EXTENSIONS.get(media_type)
    if not extension or not 8 <= len(content) <= MAX_BYTES:
        raise HTTPException(422, "Only PNG/JPEG images up to 2 MB are supported")
    if media_type == "image/png" and not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(422, "Invalid PNG signature")
    if media_type == "image/jpeg" and not (
        content.startswith(b"\xff\xd8\xff") and content.endswith(b"\xff\xd9")
    ):
        raise HTTPException(422, "Invalid JPEG signature")
    try:
        with Image.open(io.BytesIO(content)) as image:
            expected = "PNG" if media_type == "image/png" else "JPEG"
            if image.width * image.height > 20_000_000 or image.format != expected:
                raise HTTPException(422, "Unsupported image dimensions or format")
            image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "Invalid image content") from exc
    return extension


def upload(
    store, actor: dict, form_id: str, content: bytes, media_type: str, directory: Path
) -> dict:
    extension = validate_image(content, media_type)
    tables = store.snapshot()["tables"]
    form, _, cycle = form_context(tables, actor, form_id)
    if form["state"] != "DRAFT" or cycle["state"] != "ACTIVE":
        raise HTTPException(409, "Review form is not open for attachments")
    attachment_id = str(uuid4())
    filename = attachment_id + extension
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename
    fd, temporary = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        row = {
            "id": attachment_id,
            "organisation_id": actor["organisationId"],
            "owner_employee_id": actor["employeeId"],
            "media_type": media_type,
            "filename": filename,
            "size_bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "scan_status": "UNAVAILABLE_DEMO",
            "created_at": datetime.now(UTC).isoformat(),
        }
        with store.transaction() as current:
            current_form, _, current_cycle = form_context(current, actor, form_id)
            if current_form["state"] != "DRAFT" or current_cycle["state"] != "ACTIVE":
                raise HTTPException(409, "Review form closed during upload")
            current["attachments"].append(row)
            current["review_attachment_links"].append(
                {
                    "id": str(uuid4()),
                    "organisation_id": actor["organisationId"],
                    "form_id": form_id,
                    "attachment_id": attachment_id,
                }
            )
        return row
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        Path(temporary).unlink(missing_ok=True)


def download(store, actor: dict, attachment_id: str, directory: Path) -> tuple[dict, Path]:
    tables = store.snapshot()["tables"]
    attachment = find(tables["attachments"], attachment_id)
    if not attachment or attachment["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Attachment not found")
    links = [
        link for link in tables["review_attachment_links"] if link["attachment_id"] == attachment_id
    ]
    if not links:
        raise HTTPException(404, "Attachment not linked")
    form = find(tables["review_forms"], links[0]["form_id"])
    assignment, cycle = assignment_context(tables, actor, form["assignment_id"])
    published = any(
        result["cycle_id"] == cycle["id"]
        and result["employee_id"] == assignment["employee_id"]
        and result.get("published_at")
        for result in tables["review_results"]
    )
    allowed = (
        actor["role"] == "ADMIN"
        or form["author_id"] == actor["employeeId"]
        or (
            form["form_type"] == "SELF"
            and assignment["reviewer_id"] == actor["employeeId"]
            and form["state"] == "SUBMITTED"
        )
        or (published and assignment["employee_id"] == actor["employeeId"])
    )
    if not allowed:
        raise HTTPException(404, "Attachment not found")
    path = (directory / attachment["filename"]).resolve()
    if (
        path.parent != directory.resolve()
        or path.suffix not in MIME_EXTENSIONS.values()
        or not path.is_file()
    ):
        raise HTTPException(404, "Attachment file unavailable")
    return attachment, path
