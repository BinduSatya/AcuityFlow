import io
from datetime import UTC, datetime, timedelta
from pathlib import Path
from textwrap import wrap
from uuid import uuid4

from docx import Document
from fastapi import HTTPException
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from .audit_service import append_audit
from .object_storage import (
    S3Storage,
    find_local_file,
    object_reference,
    record_reference,
    require_s3,
    write_local_file,
)
from .services import find

MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def review_export_rows(tables: dict, actor: dict, result_id: str) -> list[tuple[str, str]]:
    result = find(tables["review_results"], result_id)
    if not result or result["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Review result not found")
    assignments = [
        row
        for row in tables["review_assignments"]
        if row["cycle_id"] == result["cycle_id"]
        and row["employee_id"] == result["employee_id"]
        and row["state"] != "REPLACED"
    ]
    visible = actor["role"] == "ADMIN" or actor["employeeId"] == result["employee_id"]
    if not visible or (actor["role"] != "ADMIN" and not result.get("published_at")):
        raise HTTPException(404, "Review result not found")
    cycle = find(tables["review_cycles"], result["cycle_id"])
    employee = find(tables["employees"], result["employee_id"])
    rows = [
        ("Cycle", cycle["name"]),
        ("Employee", employee["display_name"]),
        ("Evaluation period", f"{cycle['period_start']} to {cycle['period_end']}"),
        ("Status", "Published" if result.get("published_at") else "Approved"),
        ("Final human score", str(result["final_score"])),
        ("Result version", str(result["result_version"])),
        ("Correction reason", result.get("correction_reason") or ""),
        ("Consolidation method", result["method"]),
        ("Approved at", str(result.get("approved_at"))),
        ("Published at", str(result.get("published_at"))),
    ]
    for assignment in assignments:
        reviewer = find(tables["employees"], assignment["reviewer_id"])
        rows.append(
            ("Reviewer", reviewer["display_name"] if reviewer else assignment["reviewer_id"])
        )
        rows.append(("Reviewer weight", str(assignment["reviewer_weight"])))
        metrics = {
            metric["id"]: metric
            for metric in tables["review_metrics"]
            if metric["template_id"] == assignment["effective_template_id"]
        }
        for form in tables["review_forms"]:
            if form["assignment_id"] != assignment["id"]:
                continue
            rows.append(("Form", f"{form['form_type']} ({form['state']})"))
            for response in tables["review_responses"]:
                if response["form_id"] != form["id"]:
                    continue
                metric = metrics.get(response["metric_id"])
                if not metric:
                    continue
                rows.append((f"{metric['title']} — response", response.get("response_text") or ""))
                rows.append((f"{metric['title']} — human score", str(response.get("human_score"))))
                rows.append((f"{metric['title']} — rationale", response.get("rationale") or ""))
                rows.append((f"{metric['title']} — rubric", metric.get("rubric") or ""))
                for link in tables["review_evidence_links"]:
                    if link["response_id"] == response["id"]:
                        rows.append(
                            (
                                "Evidence reference",
                                f"{link['evidence_id']} v{link['evidence_version']}",
                            )
                        )
                for suggestion in tables["review_ai_suggestions"]:
                    if suggestion["response_id"] == response["id"]:
                        rows.append(("AI suggested score", str(suggestion.get("suggested_score"))))
    return rows


def cycle_export_rows(tables: dict, actor: dict, cycle_id: str) -> list[tuple[str, str]]:
    if actor["role"] != "ADMIN":
        raise HTTPException(403, "Admin cycle export required")
    cycle = find(tables["review_cycles"], cycle_id)
    if not cycle or cycle["organisation_id"] != actor["organisationId"]:
        raise HTTPException(404, "Review cycle not found")
    template = find(tables["review_templates"], cycle["template_id"])
    rows = [
        ("Cycle", cycle["name"]),
        ("Evaluation period", f"{cycle['period_start']} to {cycle['period_end']}"),
        ("Cycle state", cycle["state"]),
        ("Template", template["name"] if template else cycle["template_id"]),
        ("Consolidation method", cycle["consolidation_method"]),
    ]
    assignments = sorted(
        (row for row in tables["review_assignments"] if row["cycle_id"] == cycle_id),
        key=lambda row: (row["employee_id"], row["reviewer_id"], row["id"]),
    )
    for assignment in assignments:
        employee = find(tables["employees"], assignment["employee_id"])
        reviewer = find(tables["employees"], assignment["reviewer_id"])
        rows.extend(
            [
                ("Assignment ID", assignment["id"]),
                ("Employee", employee["display_name"] if employee else assignment["employee_id"]),
                ("Reviewer", reviewer["display_name"] if reviewer else assignment["reviewer_id"]),
                ("Reviewer weight", str(assignment["reviewer_weight"])),
                ("Assignment state", assignment["state"]),
            ]
        )
        metrics = {
            metric["id"]: metric
            for metric in tables["review_metrics"]
            if metric["template_id"] == assignment["effective_template_id"]
        }
        for form in tables["review_forms"]:
            if form["assignment_id"] != assignment["id"]:
                continue
            rows.append(("Form", f"{form['form_type']} ({form['state']})"))
            for response in tables["review_responses"]:
                if response["form_id"] != form["id"]:
                    continue
                metric = metrics.get(response["metric_id"])
                if metric:
                    rows.extend(
                        [
                            ("Metric", metric["title"]),
                            ("Metric rubric", metric.get("rubric") or ""),
                            ("Metric weight", str(metric["weight"])),
                            ("Response", response.get("response_text") or ""),
                            ("Human score", str(response.get("human_score"))),
                            ("Rationale", response.get("rationale") or ""),
                        ]
                    )
                    for link in tables["review_evidence_links"]:
                        if link["response_id"] == response["id"]:
                            rows.append(
                                (
                                    "Evidence reference",
                                    f"{link['evidence_id']} v{link['evidence_version']}",
                                )
                            )
                    for suggestion in tables["review_ai_suggestions"]:
                        if suggestion["response_id"] == response["id"]:
                            rows.append(
                                ("AI suggested score", str(suggestion.get("suggested_score")))
                            )
    for exception in tables["review_cycle_exceptions"]:
        if exception["cycle_id"] == cycle_id:
            rows.append(
                (
                    "Reviewer exception",
                    f"{exception['employee_id']}: {exception['state']} - {exception['reason']}",
                )
            )
    for result in sorted(
        (row for row in tables["review_results"] if row["cycle_id"] == cycle_id),
        key=lambda row: (row["employee_id"], row["result_version"]),
    ):
        rows.extend(
            [
                ("Result employee", result["employee_id"]),
                ("Result version", str(result["result_version"])),
                ("Final human score", str(result["final_score"])),
                ("Approved at", str(result.get("approved_at"))),
                ("Published at", str(result.get("published_at"))),
                ("Correction reason", result.get("correction_reason") or ""),
            ]
        )
    return rows


def safe_cell(value: str) -> str:
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value


def render(rows: list[tuple[str, str]], file_format: str) -> bytes:
    output = io.BytesIO()
    if file_format == "pdf":
        page = canvas.Canvas(output, pagesize=A4)
        y = 800
        page.setFont("Helvetica", 10)
        for label, value in rows:
            for line in wrap(f"{label}: {value}", 95) or [""]:
                if y < 50:
                    page.showPage()
                    page.setFont("Helvetica", 10)
                    y = 800
                page.drawString(40, y, line.encode("latin-1", "replace").decode("latin-1"))
                y -= 15
        page.save()
    elif file_format == "docx":
        document = Document()
        document.add_heading("AcuityFlow review", 0)
        for label, value in rows:
            document.add_paragraph(f"{label}: {value}")
        document.save(output)
    elif file_format == "xlsx":
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Review"
        sheet.append(["Field", "Value"])
        for label, value in rows:
            sheet.append([safe_cell(label), safe_cell(value)])
        workbook.save(output)
    else:
        raise HTTPException(422, "Unsupported export format")
    return output.getvalue()


def create_export(
    store,
    actor: dict,
    result_id: str,
    file_format: str,
    directory: Path,
    resource_type: str = "review_result",
    *,
    object_storage: S3Storage | None = None,
) -> dict:
    if file_format not in MIME:
        raise HTTPException(422, "Unsupported export format")
    if resource_type not in {"review_result", "review_cycle"}:
        raise HTTPException(422, "Unsupported export resource")
    rows_for_resource = cycle_export_rows if resource_type == "review_cycle" else review_export_rows
    rows = rows_for_resource(store.snapshot()["tables"], actor, result_id)
    rows.append(("Exported at", datetime.now(UTC).isoformat()))
    content = render(rows, file_format)
    export_id = str(uuid4())
    filename = f"{export_id}.{file_format}"
    reference = None
    target = None
    if object_storage:
        reference = object_storage.put(
            f"reports/{export_id}/1.{file_format}", content, MIME[file_format]
        )
    else:
        target = write_local_file(directory, filename, content)
    try:
        now = datetime.now(UTC)
        job = {
            "id": export_id,
            "organisation_id": actor["organisationId"],
            "actor_id": actor["employeeId"],
            "resource_type": resource_type,
            "resource_id": result_id,
            "format": file_format,
            "status": "READY",
            "filename": filename,
            "size_bytes": len(content),
            "created_at": now.isoformat(),
            "expires_at": (now + timedelta(hours=1)).isoformat(),
        }
        with store.transaction() as tables:
            rows_for_resource(tables, actor, result_id)
            tables["export_jobs"].append(job)
            if reference:
                record_reference(tables, job, reference)
            append_audit(
                tables,
                actor["organisationId"],
                actor["employeeId"],
                "REVIEW_CYCLE_EXPORTED" if resource_type == "review_cycle" else "REVIEW_EXPORTED",
                resource_type,
                result_id,
                after={"format": file_format, "export_id": export_id},
            )
        return job
    except Exception as exc:
        if target:
            target.unlink(missing_ok=True)
        if isinstance(exc, HTTPException) and object_storage and reference:
            object_storage.discard(reference)
        raise


def _authorized_export(store, actor: dict, export_id: str) -> tuple[dict, dict | None]:
    tables = store.snapshot()["tables"]
    job = find(tables["export_jobs"], export_id)
    if (
        not job
        or job["organisation_id"] != actor["organisationId"]
        or job["actor_id"] != actor["employeeId"]
    ):
        raise HTTPException(404, "Export not found")
    if job["status"] != "READY" or datetime.fromisoformat(job["expires_at"]) <= datetime.now(UTC):
        raise HTTPException(410, "Export expired")
    if job["resource_type"] == "review_cycle":
        cycle_export_rows(tables, actor, job["resource_id"])
    else:
        review_export_rows(tables, actor, job["resource_id"])
    return job, object_reference(tables, export_id)


def _local_export(directory: Path, job: dict) -> Path:
    path = find_local_file(directory, job["filename"], {"." + job["format"]})
    if path is None:
        raise HTTPException(404, "Export file unavailable")
    return path


def get_export(
    store,
    actor: dict,
    export_id: str,
    directory: Path,
    *,
    object_storage: S3Storage | None = None,
) -> tuple[dict, Path | bytes]:
    job, reference = _authorized_export(store, actor, export_id)
    if reference:
        return job, require_s3(object_storage).read(reference["object"])
    return job, _local_export(directory, job)


def export_details(
    store,
    actor: dict,
    export_id: str,
    directory: Path,
    *,
    object_storage: S3Storage | None = None,
) -> dict:
    job, reference = _authorized_export(store, actor, export_id)
    if reference:
        require_s3(object_storage).check(reference["object"])
    else:
        _local_export(directory, job)
    return job
