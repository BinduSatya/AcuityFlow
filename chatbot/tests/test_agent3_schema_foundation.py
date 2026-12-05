import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from memory import session_manager


class Agent3SchemaFoundationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(session_manager, "DB_PATH", Path(self.temp_dir.name) / "conversations.sqlite3")
        self.db_patch.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def login(self, user_id):
        return self.client.post("/api/demo/login", json={"user_id": user_id})

    def test_status_uses_local_seed_without_exposing_database_credentials(self):
        self.assertEqual(self.login("507e3b7e-1c51-5467-bddf-cb7f53d811cf").status_code, 200)
        with patch(
            "services.analytics.schema_discovery.get_settings",
            return_value=SimpleNamespace(analytics_database_url="", analytics_discovery_schemas=[]),
        ):
            response = self.client.get("/api/agent3/schema/status")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["database_configured"])
        self.assertEqual(payload["source"], "phase2_seed")
        self.assertNotIn("database_url", payload)
        self.assertNotIn("password", str(payload).casefold())

    def test_only_admin_can_request_live_schema_discovery(self):
        self.assertEqual(self.login("c23cca9d-91a2-5c27-8f35-7f0efa019139").status_code, 200)
        response = self.client.post("/api/agent3/schema/discover")
        self.assertEqual(response.status_code, 403)

    def test_admin_discovers_local_seed_when_database_unconfigured(self):
        self.assertEqual(self.login("507e3b7e-1c51-5467-bddf-cb7f53d811cf").status_code, 200)
        with patch(
            "services.analytics.schema_discovery.get_settings",
            return_value=SimpleNamespace(analytics_database_url="", analytics_discovery_schemas=[]),
        ):
            response = self.client.post("/api/agent3/schema/discover")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["table_count"], 16)
        self.assertEqual(response.json()["database"], "Phase 2 local seed")


if __name__ == "__main__":
    unittest.main()
