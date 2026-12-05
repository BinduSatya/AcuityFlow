"""Private S3 files attached to native PostgreSQL review records."""

import asyncio
import io
from typing import Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from PIL import Image
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .attachments_service import MAX_BYTES, validate_image
from .exports_service import MIME, render
from .object_storage import ObjectReference, require_s3, stored_file_response
from .relational_reviews import deadline_passed, require_review_admin, review_context
from .relational_work import audit, require_current_item, required, row, rows, scoped_item, secured

router = APIRouter(prefix="/api/v2")


class PublicationExport(BaseModel):
    format: Literal["pdf", "docx", "xlsx"] = "pdf"


class CycleExport(PublicationExport):
    review_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=300)


def _source(conn, review_id: UUID, submission_id: UUID, *, lock: bool = False):
    review = review_context(conn, review_id, lock=lock)
    submission = required(
        row(
            conn,
            """SELECT * FROM review.review_submissions WHERE id=%s AND review_id=%s"""
            + (" FOR UPDATE" if lock else ""),
            (submission_id, review_id),
        ),
        "Review submission",
    )
    return review, submission


def _assigned_to(review: dict, submission: dict, actor) -> bool:
    if submission["kind"] == "self":
        return (
            review["employee_id"] == actor.user_id
            and submission["author_id"] == actor.user_id
            and "review.self" in actor.permissions
        )
    if submission["kind"] == "feedback":
        return (
            submission["assignee_id"] == actor.user_id
            and "MANAGER" in actor.roles
            and "review.feedback" in actor.permissions
        )
    if submission["kind"] == "formal" and "ADMIN" in actor.roles:
        require_review_admin(review, actor)
        return submission["author_id"] == actor.user_id and "review.formal" in actor.permissions
    return False


def _submission_access(conn, review: dict, submission: dict, actor, *, uploading: bool) -> None:
    kind = submission["kind"]
    if review["organisation_id"] != actor.organisation_id or kind not in {
        "self",
        "feedback",
        "formal",
    }:
        raise HTTPException(404, "Review submission not found")
    is_admin = "ADMIN" in actor.roles and review["admin_id"] == actor.user_id
    if not (not uploading and is_admin) and not _assigned_to(review, submission, actor):
        raise HTTPException(404, "Review submission not found")
    if not uploading:
        return
    if submission["state"] in {"waived", "superseded"}:
        raise HTTPException(409, "Review submission is closed for attachments")
    if kind == "formal" and review["publication_id"]:
        formal = row(
            conn,
            """SELECT id FROM review.review_submissions
               WHERE review_id=%s AND kind='formal' AND state IN ('submitted','draft')
                 AND revision>(SELECT old.revision FROM review.review_submissions publication
                   JOIN review.review_submissions old
                     ON old.id=(publication.answers->>'formal_submission_id')::uuid
                   WHERE publication.id=%s)
               ORDER BY revision DESC LIMIT 1""",
            (review["id"], review["publication_id"]),
        )
        if formal and formal["id"] == submission["id"]:
            return
    if review["state"] != "draft" or (kind != "formal" and deadline_passed(conn, review, kind)):
        raise HTTPException(409, "Review is closed for attachments")


def _publication_access(conn, review: dict, publication: dict, actor) -> None:
    actor.require("report.read")
    if (
        review["organisation_id"] != actor.organisation_id
        or publication["kind"] != "publication"
        or publication["state"] != "published"
    ):
        raise HTTPException(404, "Published review not found")
    current = row(
        conn,
        "SELECT revision FROM review.review_submissions WHERE id=%s",
        (review["publication_id"],),
    )
    if current is None or publication["revision"] > current["revision"]:
        raise HTTPException(404, "Published review not found")
    is_admin = "ADMIN" in actor.roles and review["admin_id"] == actor.user_id
    is_recipient = (
        review["employee_id"] == actor.user_id and publication["recipient_id"] == actor.user_id
    )
    if not is_admin and not is_recipient:
        raise HTTPException(404, "Published review not found")


def _sanitize_image(content: bytes, media_type: str) -> tuple[bytes, str]:
    extension = validate_image(content, media_type)
    try:
        output = io.BytesIO()
        with Image.open(io.BytesIO(content)) as image:
            mode, file_format = ("RGBA", "PNG") if extension == ".png" else ("RGB", "JPEG")
            # Make a fresh image so source metadata and opaque trailing bytes are discarded.
            decoded = image.convert(mode)
            decoded.info.clear()
            decoded.save(output, format=file_format)
    except (ValueError, OSError) as exc:
        raise HTTPException(422, "Unable to sanitize the uploaded image") from exc
    sanitized = output.getvalue()
    if len(sanitized) > MAX_BYTES:
        raise HTTPException(422, "Sanitized image exceeds 2 MB")
    return sanitized, extension


def _public_file(record: dict) -> dict:
    return {
        key: record[key]
        for key in (
            "id",
            "source_kind",
            "source_id",
            "filename",
            "mime_type",
            "size_bytes",
            "checksum",
            "scan_state",
            "created_at",
        )
    }


def _insert_file(
    conn,
    actor,
    *,
    file_id: UUID,
    scope: dict,
    source_id: UUID,
    source_kind: str,
    filename: str,
    media_type: str,
    scan_state: str,
    reference: ObjectReference,
) -> dict:
    file = row(
        conn,
        """INSERT INTO ops.attachments
              (id,owner_id,source_kind,source_id,bucket,object_key,object_version,
               filename,mime_type,size_bytes,checksum,scan_state,access_scope)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            file_id,
            actor.user_id,
            source_kind,
            source_id,
            reference["bucket"],
            reference["key"],
            reference["version_id"],
            filename,
            media_type,
            reference["size_bytes"],
            reference["sha256"],
            scan_state,
            Jsonb(scope),
        ),
    )
    audit(conn, actor, "attachment", "created", {**_public_file(file), "version": file["version"]})
    return _public_file(file)


def _save_file(request, storage, reference, persist, *, permission="review.read"):
    try:
        return secured(request, permission, persist)
    except HTTPException:
        storage.discard(reference)
        raise


@router.post("/reviews/{review_id}/submissions/{submission_id}/attachments", status_code=201)
async def upload_attachment(review_id: UUID, submission_id: UUID, request: Request):
    def check(conn, actor):
        review, submission = _source(conn, review_id, submission_id)
        _submission_access(conn, review, submission, actor, uploading=True)

    await asyncio.to_thread(secured, request, "review.read", check)
    media_type = request.headers.get("content-type", "")
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > MAX_BYTES:
            raise HTTPException(413, "Attachment exceeds 2 MB")

    def save():
        storage = require_s3(request.app.state.object_storage)
        image, extension = _sanitize_image(bytes(content), media_type)
        file_id = uuid4()
        filename = f"review-attachment{extension}"
        reference = storage.put(f"files/{file_id}/{filename}", image, media_type)

        def insert(conn, actor):
            review, submission = _source(conn, review_id, submission_id, lock=True)
            _submission_access(conn, review, submission, actor, uploading=True)
            return _insert_file(
                conn,
                actor,
                file_id=file_id,
                scope={"review_id": str(review_id)},
                source_id=submission_id,
                source_kind="review_submission",
                filename=filename,
                media_type=media_type,
                scan_state="image_sanitized",
                reference=reference,
            )

        return _save_file(request, storage, reference, insert)

    return await asyncio.to_thread(save)


@router.get("/reviews/{review_id}/submissions/{submission_id}/attachments")
def list_attachments(
    review_id: UUID,
    submission_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        review, submission = _source(conn, review_id, submission_id)
        _submission_access(conn, review, submission, actor, uploading=False)
        return [
            _public_file(record)
            for record in rows(
                conn,
                """SELECT * FROM ops.attachments
                   WHERE source_kind='review_submission' AND source_id=%s
                     AND access_scope->>'review_id'=%s
                   ORDER BY created_at,id LIMIT %s OFFSET %s""",
                (submission_id, str(review_id), limit, offset),
            )
        ]

    return secured(request, "review.read", load)


def _publication_rows(review: dict, publication: dict) -> list[tuple[str, str]]:
    answers = publication["answers"]
    scores = publication["scores"]
    output = [
        ("Review", str(review["id"])),
        ("Employee", review["employee_name"]),
        ("Cycle", review["cycle_name"]),
        ("Period", f"{review['period_start']} – {review['period_end']}"),
        ("Template", f"{review['template_name']} r{review['template_revision']}"),
        ("Publication revision", str(publication["revision"])),
        ("Published at", publication["submitted_at"].isoformat()),
        ("Rationale", str(answers.get("rationale", ""))),
    ]
    scoring = scores.get("scoring")
    if scoring:
        output.extend(
            [
                ("Scoring policy", scoring["mode"].replace("_", " ")),
                ("Score range", f"{scoring['min']}–{scoring['max']}"),
                ("Missing ratings", scoring["missing"]),
            ]
        )
    score = scores.get("weighted_score")
    if score is not None:
        output.append(("Weighted score", str(score)))
    if scores.get("rating_band"):
        output.append(("Rating band", scores["rating_band"]))
    responses = answers.get("answers", {})
    for question in review["definition"]["questions"]:
        code = question["code"]
        answer = responses.get(code)
        if code in responses and answer is None:
            answer = "N/A"
        output.append((question["prompt"], str(answer) if answer is not None else ""))
        question_score = scores.get("questions", {}).get(code)
        if question.get("scored"):
            output.append(("Criterion weight", str(question.get("weight", 1))))
            if question_score is not None:
                output.append(("Criterion score", str(question_score)))
    for evidence in answers.get("evidence", []):
        output.append(("Evidence revision", f"{evidence['id']} r{evidence['revision']}"))
        if evidence.get("summary"):
            output.append(("Evidence summary", evidence["summary"]))
        if evidence.get("source_id"):
            output.append(("Evidence source", f"{evidence['source_kind']} {evidence['source_id']}"))
    for goal in answers.get("goals", []):
        output.append(("Goal", goal["objective"]))
        output.append(("Goal version", str(goal["version"])))
        output.append(("Goal target", goal["target"].get("description", "")))
        output.append(("Goal due", goal["due_date"] or ""))
        output.append(("Goal status", goal["state"]))
        if goal["progress"] is not None:
            output.append(("Goal progress", f"{goal['progress']}%"))
    return output


@router.post("/reviews/{review_id}/publications/{publication_id}/exports", status_code=201)
def export_publication(
    review_id: UUID, publication_id: UUID, payload: PublicationExport, request: Request
):
    def get_source(conn, actor):
        review, publication = _source(conn, review_id, publication_id)
        _publication_access(conn, review, publication, actor)
        return review, publication

    review, publication = secured(request, "review.read", get_source)
    storage = require_s3(request.app.state.object_storage)
    media_type = MIME[payload.format]
    filename = f"acuityflow-review.{payload.format}"
    file_id = uuid4()
    content = render(_publication_rows(review, publication), payload.format)
    reference = storage.put(
        f"reports/{file_id}/{publication['revision']}.{payload.format}", content, media_type
    )

    def insert(conn, actor):
        get_source(conn, actor)
        return _insert_file(
            conn,
            actor,
            file_id=file_id,
            scope={"review_id": str(review_id)},
            source_id=publication_id,
            source_kind="review_publication",
            filename=filename,
            media_type=media_type,
            scan_state="generated",
            reference=reference,
        )

    return _save_file(request, storage, reference, insert)


def _cycle_publications(conn, actor, cycle_id, *, review_ids=None, publication_ids=None):
    actor.require("report.read", role="ADMIN")
    cycle = required(
        row(
            conn,
            """SELECT c.id,c.name AS cycle_name,c.period_start,c.period_end,
                      t.name AS template_name,t.revision AS template_revision,t.definition
               FROM review.review_cycles c JOIN review.review_templates t ON t.id=c.template_id
               WHERE c.id=%s AND c.organisation_id=%s AND c.created_by=%s""",
            (cycle_id, actor.organisation_id, actor.user_id),
        ),
        "Review cycle",
    )
    publications = rows(
        conn,
        """SELECT r.id AS review_id,employee.display_name AS employee_name,
                  publication.id,publication.revision,publication.submitted_at,
                  publication.answers,publication.scores
           FROM review.reviews r
           JOIN people.users employee ON employee.id=r.employee_id
           JOIN review.review_submissions current ON current.id=r.publication_id
           JOIN review.review_submissions publication
             ON publication.review_id=r.id AND publication.kind='publication'
               AND publication.state='published' AND publication.revision<=current.revision
           WHERE r.cycle_id=%s AND r.admin_id=%s
             AND (%s::uuid[] IS NULL OR r.id=ANY(%s))
             AND ((%s::uuid[] IS NULL AND publication.id=current.id) OR publication.id=ANY(%s))
           ORDER BY employee.display_name,r.id""",
        (cycle_id, actor.user_id, review_ids, review_ids, publication_ids, publication_ids),
    )
    if publication_ids is not None and {p["id"] for p in publications} != set(publication_ids):
        raise HTTPException(404, "Review cycle export unavailable")
    if not publications or (
        review_ids is not None and {p["review_id"] for p in publications} != set(review_ids)
    ):
        raise HTTPException(409, "Select published reviews in this cycle")
    return cycle, publications


@router.post("/review-cycles/{cycle_id}/exports", status_code=201)
def export_cycle(cycle_id: UUID, payload: CycleExport, request: Request):
    def get_source(conn, actor):
        return _cycle_publications(conn, actor, cycle_id, review_ids=payload.review_ids)

    cycle, publications = secured(request, "report.read", get_source, role="ADMIN")
    output = [("Review cycle", cycle["cycle_name"]), ("Results", str(len(publications)))]
    publication_ids = [item["id"] for item in publications]
    for item in publications:
        review = {**cycle, "id": item["review_id"], "employee_name": item["employee_name"]}
        output.extend(_publication_rows(review, item))
    storage = require_s3(request.app.state.object_storage)
    media_type = MIME[payload.format]
    file_id = uuid4()
    filename = f"acuityflow-cycle-review.{payload.format}"
    reference = storage.put(
        f"reports/{file_id}/cycle.{payload.format}", render(output, payload.format), media_type
    )

    def insert(conn, actor):
        _cycle_publications(conn, actor, cycle_id, publication_ids=publication_ids)
        return _insert_file(
            conn,
            actor,
            file_id=file_id,
            scope={"publication_ids": [str(item) for item in publication_ids]},
            source_id=cycle_id,
            source_kind="review_cycle",
            filename=filename,
            media_type=media_type,
            scan_state="generated",
            reference=reference,
        )

    return _save_file(request, storage, reference, insert, permission="report.read")


@router.get("/review-files/{file_id}/download")
def download_file(file_id: UUID, request: Request):
    def load(conn, actor):
        file = required(
            row(
                conn,
                """SELECT * FROM ops.attachments WHERE id=%s AND
                   source_kind IN ('review_submission','review_publication','review_cycle')""",
                (file_id,),
            ),
            "Review file",
        )
        if file["source_kind"] == "review_cycle":
            if file["owner_id"] != actor.user_id or file["scan_state"] != "generated":
                raise HTTPException(404, "Review file unavailable")
            _cycle_publications(
                conn,
                actor,
                file["source_id"],
                publication_ids=[UUID(item) for item in file["access_scope"]["publication_ids"]],
            )
            return file
        review, submission = _source(
            conn, UUID(file["access_scope"]["review_id"]), file["source_id"]
        )
        if file["source_kind"] == "review_submission" and file["scan_state"] == "image_sanitized":
            _submission_access(conn, review, submission, actor, uploading=False)
        elif file["source_kind"] == "review_publication" and file["scan_state"] == "generated":
            _publication_access(conn, review, submission, actor)
        else:
            raise HTTPException(404, "Review file unavailable")
        return file

    return _download(request, secured(request, "review.read", load))


def _download(request, file):
    storage = require_s3(request.app.state.object_storage)
    data = storage.read(
        {
            "bucket": file["bucket"],
            "key": file["object_key"],
            "version_id": file["object_version"],
            "sha256": file["checksum"],
            "size_bytes": file["size_bytes"],
        }
    )
    return stored_file_response(data, media_type=file["mime_type"], filename=file["filename"])


@router.post("/work-items/{item_id}/attachments", status_code=201)
async def upload_work_file(
    item_id: UUID,
    request: Request,
    filename: str = Query("attachment", min_length=1, max_length=200),
):
    def check(conn, actor, *, lock=False):
        item = scoped_item(conn, actor, item_id, lock=lock)
        require_current_item(item)
        return item

    await asyncio.to_thread(secured, request, "work.write", check)
    original_name = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not original_name or original_name in {".", ".."} or not original_name.isprintable():
        raise HTTPException(422, "Invalid attachment filename")
    content_type = request.headers.get("content-type", "").partition(";")[0].lower()
    media_type = (
        content_type if content_type in {"image/png", "image/jpeg"} else "application/octet-stream"
    )
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Attachment exceeds 2 MB")
        content.extend(chunk)

    if not content:
        raise HTTPException(422, "Attachment is empty")

    def save():
        storage = require_s3(request.app.state.object_storage)
        data = bytes(content)
        scan_state = "download_only"
        if media_type in {"image/png", "image/jpeg"}:
            data, _ = _sanitize_image(data, media_type)
            scan_state = "image_sanitized"
        file_id = uuid4()
        reference = storage.put(f"files/{file_id}/attachment", data, media_type)

        def insert(conn, actor):
            item = check(conn, actor, lock=True)
            return _insert_file(
                conn,
                actor,
                file_id=file_id,
                scope={"project_id": str(item["project_id"])},
                source_id=item_id,
                source_kind="work_item",
                filename=original_name,
                media_type=media_type,
                scan_state=scan_state,
                reference=reference,
            )

        return _save_file(request, storage, reference, insert, permission="work.write")

    return await asyncio.to_thread(save)


@router.get("/work-items/{item_id}/attachments")
def list_work_files(
    item_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        scoped_item(conn, actor, item_id)
        return [
            _public_file(file)
            for file in rows(
                conn,
                """
            SELECT * FROM ops.attachments WHERE source_kind='work_item' AND source_id=%s
            ORDER BY created_at,id LIMIT %s OFFSET %s
        """,
                (item_id, limit, offset),
            )
        ]

    return secured(request, "work.read", load)


@router.get("/work-items/{item_id}/attachments/{file_id}/download")
def download_work_file(item_id: UUID, file_id: UUID, request: Request):
    def load(conn, actor):
        scoped_item(conn, actor, item_id)
        return required(
            row(
                conn,
                """
            SELECT * FROM ops.attachments WHERE id=%s AND source_id=%s AND source_kind='work_item'
                AND scan_state IN ('image_sanitized','download_only')
        """,
                (file_id, item_id),
            ),
            "Work item attachment",
        )

    file = secured(request, "work.read", load)
    response = _download(request, {**file, "filename": "attachment"})
    response.headers["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(
        file["filename"], safe=""
    )
    return response
