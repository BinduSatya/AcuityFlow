import io
import re
import shutil
import subprocess
import zlib
from zipfile import ZipFile

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import Settings
from app.exports_service import render, safe_cell
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_private_review_exports_open_in_all_formats(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        exports_dir=tmp_path / "exports",
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "mira@example.test")
        for file_format in ("pdf", "docx", "xlsx"):
            created = http.post(
                "/api/v1/exports",
                headers=headers,
                json={"result_id": "result-oct", "format": file_format},
            )
            assert created.status_code == 201, created.text
            export_id = created.json()["id"]
            download = http.get(f"/api/v1/exports/{export_id}/download")
            assert download.status_code == 200
            if file_format == "pdf":
                assert download.content.startswith(b"%PDF")
            elif file_format == "docx":
                with ZipFile(io.BytesIO(download.content)) as archive:
                    assert "word/document.xml" in archive.namelist()
            else:
                workbook = load_workbook(io.BytesIO(download.content), read_only=True)
                assert workbook.active["B1"].value == "Value"
        headers = authenticate(http, "leo@example.test")
        assert http.get(f"/api/v1/exports/{export_id}/download").status_code == 404
        assert (
            http.post(
                "/api/v1/exports",
                headers=headers,
                json={"result_id": "result-oct", "format": "pdf"},
            ).status_code
            == 404
        )


def test_spreadsheet_formula_text_is_escaped():
    assert safe_cell("=1+1") == "'=1+1"
    assert safe_cell("ordinary") == "ordinary"


def test_unicode_pdf_keeps_searchable_devanagari_and_stable_font_registry():
    from reportlab.pdfbase import pdfmetrics

    before = set(pdfmetrics.getRegisteredFontNames())
    content = render([("Employee", "Mira Iyer — मीरा अय्यर")], "pdf")
    after_first = set(pdfmetrics.getRegisteredFontNames())
    render([("Employee", "Mira Iyer — मीरा अय्यर")], "pdf")
    assert set(pdfmetrics.getRegisteredFontNames()) == after_first
    assert len(after_first - before) <= 2
    assert b"/ToUnicode" in content

    # The compressed ToUnicode CMap must map the original Devanagari codepoints.
    cmaps = []
    for match in re.finditer(rb"stream\n", content):
        end = content.find(b"endstream", match.end())
        if end < 0:
            continue
        try:
            decoded = zlib.decompress(content[match.end() : end].strip(b"\r\n"))
        except zlib.error:
            continue
        if b"begincmap" in decoded:
            cmaps.append(decoded)
    assert any(b"<092E>" in cmap and b"<0940>" in cmap for cmap in cmaps)

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        extracted = subprocess.run(
            [pdftotext, "-layout", "-", "-"], input=content, check=True, capture_output=True
        ).stdout.decode("utf-8")
        assert "मीरा अय्यर" in extracted


def test_pdf_blank_lines_and_long_rows_are_preserved_and_paginated():
    blank_lines = render([("Notes", "first\n\nlast")], "pdf")
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        extracted = subprocess.run(
            [pdftotext, "-layout", "-", "-"], input=blank_lines, check=True, capture_output=True
        ).stdout.decode("utf-8")
        assert re.search(r"first\n{2,3}last", extracted)

    long_pdf = render([("Long response", "x" * 6000)], "pdf")
    assert long_pdf.startswith(b"%PDF")
    assert long_pdf.count(b"/Type /Page\n") >= 2


def test_pdf_reports_glyphs_outside_the_bundled_font_set():
    with pytest.raises(HTTPException, match=r"unsupported character U\+1F600"):
        render([("Comment", "hello 😀")], "pdf")


def test_admin_cycle_export_includes_assignments_and_forms(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        exports_dir=tmp_path / "exports",
    )
    with TestClient(create_app(settings)) as http:
        url = "/api/v1/review-cycles/cycle-nov/exports"
        headers = authenticate(http, "priya@example.test")
        assert http.post(url, headers=headers, json={"format": "xlsx"}).status_code == 403
        headers = authenticate(http)
        created = http.post(url, headers=headers, json={"format": "xlsx"})
        assert created.status_code == 201, created.text
        assert created.json()["resource_type"] == "review_cycle"
        download = http.get(f"/api/v1/exports/{created.json()['id']}/download", headers=headers)
        assert download.status_code == 200, download.text
        workbook = load_workbook(io.BytesIO(download.content), read_only=True)
        values = list(workbook.active.values)
        assert ("Cycle", "November review") in values
        assert any(row[0] == "Assignment ID" and row[1] == "as-nov-m1" for row in values)
        assert any(row[0] == "Response" for row in values)
        headers = authenticate(http, "mira@example.test")
        assert (
            http.get(
                f"/api/v1/exports/{created.json()['id']}/download", headers=headers
            ).status_code
            == 404
        )
