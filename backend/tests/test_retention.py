from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_retention_expires_tokens_and_deletes_export(tmp_path):
    exports_dir = tmp_path / "exports"
    exports_dir.mkdir()
    filename = "expired.pdf"
    (exports_dir / filename).write_bytes(b"private export")
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        exports_dir=exports_dir,
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http)
        expired = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        with http.app.state.store.transaction() as tables:
            tables["auth_sessions"].append(
                {
                    "id": "expired-session",
                    "organisation_id": "org-demo",
                    "membership_id": "mem-admin",
                    "token_digest": "old-digest",
                    "csrf_digest": "old-csrf",
                    "expires_at": expired,
                    "created_at": expired,
                    "revoked_at": None,
                }
            )
            tables["password_reset_tokens"].append(
                {
                    "id": "expired-reset",
                    "organisation_id": "org-demo",
                    "user_id": "user-admin",
                    "token_digest": "old-reset",
                    "expires_at": expired,
                    "state": "ISSUED",
                    "created_at": expired,
                    "used_at": None,
                    "revoked_at": None,
                }
            )
            tables["invitations"].append(
                {
                    "id": "expired-invite",
                    "organisation_id": "org-demo",
                    "employee_id": "emp-c4",
                    "email": "taylor@example.test",
                    "intended_role": "CONTRIBUTOR",
                    "token_hash": "old-invite",
                    "expires_at": expired,
                    "accepted_at": None,
                    "revoked_at": None,
                    "invited_by": "emp-admin",
                    "state": "ISSUED",
                }
            )
            tables["export_jobs"].append(
                {
                    "id": "expired-export",
                    "organisation_id": "org-demo",
                    "actor_id": "emp-admin",
                    "resource_type": "review_result",
                    "resource_id": "result-1",
                    "format": "pdf",
                    "status": "READY",
                    "filename": filename,
                    "size_bytes": 14,
                    "created_at": expired,
                    "expires_at": expired,
                }
            )
        response = http.post("/api/v1/retention/run-now", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json() == {
            "sessions": 1,
            "resetTokens": 1,
            "invitations": 1,
            "exports": 1,
            "filesDeleted": 1,
        }
        assert not (exports_dir / filename).exists()
        rows = http.app.state.store.snapshot()["tables"]
        assert (
            next(row for row in rows["auth_sessions"] if row["id"] == "expired-session")[
                "token_digest"
            ]
            is None
        )
        assert (
            next(row for row in rows["password_reset_tokens"] if row["id"] == "expired-reset")[
                "state"
            ]
            == "EXPIRED"
        )
        assert (
            next(row for row in rows["invitations"] if row["id"] == "expired-invite")["token_hash"]
            is None
        )
        assert http.post("/api/v1/retention/run-now", headers=headers).json()["filesDeleted"] == 0
