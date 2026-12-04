import io

from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def png_bytes():
    image = Image.new("RGB", (2, 2), color="red")
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def test_private_review_image_upload_and_scope(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        attachments_dir=tmp_path / "attachments",
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "mira@example.test")
        image = png_bytes()
        uploaded = http.post(
            "/api/v1/review-forms/as-nov-m2-self/attachments",
            headers={**headers, "content-type": "image/png"},
            content=image,
        )
        assert uploaded.status_code == 201, uploaded.text
        assert uploaded.json()["scan_status"] == "UNAVAILABLE_DEMO"
        attachment_id = uploaded.json()["id"]
        assert http.get(f"/api/v1/attachments/{attachment_id}/download").content == image
        headers = authenticate(http, "priya@example.test")
        assert http.get(f"/api/v1/attachments/{attachment_id}/download").status_code == 404
        headers = authenticate(http, "admin@example.test")
        assert http.get(f"/api/v1/attachments/{attachment_id}/download").status_code == 200


def test_attachment_rejects_spoofed_png(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        attachments_dir=tmp_path / "attachments",
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "mira@example.test")
        response = http.post(
            "/api/v1/review-forms/as-nov-m2-self/attachments",
            headers={**headers, "content-type": "image/png"},
            content=b"\x89PNG\r\n\x1a\nnot an image",
        )
        assert response.status_code == 422
