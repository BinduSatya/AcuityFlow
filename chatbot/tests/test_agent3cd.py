"""Independent security and live PostgreSQL tests for blocks 3C/3D."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import psycopg
from config import _setting
from services.analytics.sql_validator import validate_sql
from services.analytics.query_executor import execute_readonly_query
from services.analytics.schema_cache import inspect_table, schema_snapshot
from tools.analytics_tools import build_analytics_tools

ADMIN = "507e3b7e-1c51-5467-bddf-cb7f53d811cf"


class SQLTests(unittest.TestCase):
    def test_valid_aggregation(self):
        result = validate_sql("SELECT status, COUNT(*) FROM work.work_items GROUP BY status")
        self.assertTrue(result["valid"])
        self.assertIn("LIMIT 200", result["sql"])

    def test_rejections(self):
        queries = [
            "DELETE FROM work.work_items", "SELECT id FROM work.work_items; SELECT 1",
            "SELECT * FROM work.work_items", "SELECT password_hash FROM people.users",
            "SELECT pg_sleep(5) FROM work.work_items", "SELECT set_config('acuityflow.actor','x',true) FROM work.work_items",
            "SELECT nextval('x') FROM work.work_items", "SELECT current_setting('acuityflow.actor') FROM work.work_items",
            "SELECT id INTO temp_x FROM work.work_items", "SELECT id FROM work.work_items FOR UPDATE",
            "WITH x AS (DELETE FROM work.work_items RETURNING id) SELECT id FROM x",
            "SELECT id FROM pg_catalog.pg_class", "SELECT id FROM work.work_items LIMIT 99999",
            "SELECT id FROM work.work_items CROSS JOIN work.sprints",
            "SELECT description FROM work.work_items", "SELECT id FROM work_items",
            "SELECT id FROM work.work_items UNION SELECT id FROM work.sprints",
        ]
        for query in queries:
            with self.subTest(query=query), self.assertRaises(ValueError):
                validate_sql(query)


class LiveTests(unittest.TestCase):
    def query(self, sql, actor=ADMIN, org="org-phase2-demo"):
        return execute_readonly_query(sql, actor_id=actor, organisation_id=org)

    def test_admin_count(self):
        self.assertEqual(self.query("SELECT COUNT(*) FROM work.work_items")["rows"], [[89]])

    def test_unknown_user_and_org(self):
        self.assertEqual(self.query("SELECT COUNT(*) FROM work.work_items", actor="00000000-0000-0000-0000-000000000001")["rows"], [[0]])
        with self.assertRaises(ValueError):
            self.query("SELECT COUNT(*) FROM work.work_items", org="other-org")

    def test_scope(self):
        seed = json.loads((Path(__file__).resolve().parents[1]/"data_seed_bundle/data/phase2_rows.json").read_text())["tables"]
        # Use raw membership intervals to select a currently active single-project user.
        from datetime import datetime, timezone
        from services.demo_identity import _effective
        now = datetime.now(timezone.utc)
        candidates = {}
        admins = {row["user_id"] for row in seed["people.user_roles"] if row["role_code"] == "ADMIN"}
        for row in seed["people.memberships"]:
            if row.get("project_id") and _effective(row, now) and row["user_id"] not in admins:
                candidates.setdefault(row["user_id"], set()).add(row["project_id"])
        actor, allowed = next((actor, projects) for actor, projects in candidates.items() if len(projects) == 1)
        rows = self.query("SELECT project_id FROM work.work_items", actor=actor)["rows"]
        self.assertTrue(rows)
        self.assertEqual({row[0] for row in rows}, allowed)
        denied = next(row["id"] for row in seed["people.projects"] if row["id"] not in allowed)
        self.assertEqual(self.query(f"SELECT COUNT(*) FROM work.work_items WHERE project_id = '{denied}'", actor=actor)["rows"], [[0]])

    def test_database_denies_no_context_and_sensitive_columns(self):
        with psycopg.connect(_setting("ANALYTICS_QUERY_DATABASE_URL", "")) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM work.work_items").fetchone()[0], 0)
        for sql in ("SELECT description FROM work.work_items", "SELECT * FROM people.users", "DELETE FROM work.work_items"):
            with psycopg.connect(_setting("ANALYTICS_QUERY_DATABASE_URL", "")) as conn:
                with self.assertRaises(psycopg.Error):
                    conn.execute(sql)

    def test_execution_revalidates(self):
        with self.assertRaises(ValueError):
            self.query("SELECT pg_sleep(10) FROM work.work_items")

    def test_resource_limits(self):
        with self.assertRaisesRegex(ValueError, "payload"):
            self.query("SELECT '" + "x" * 4000 + "' FROM work.work_items")
        with patch("services.analytics.query_executor.MAX_ESTIMATED_COST", 0), self.assertRaisesRegex(ValueError, "cost"):
            self.query("SELECT COUNT(*) FROM work.work_items")
        result = self.query("SELECT a.id FROM work.work_items a JOIN work.work_items b ON true")
        self.assertEqual(result["row_count"], 200)
        self.assertTrue(result["may_be_truncated"])

    def test_http_trusted_identity(self):
        from fastapi.testclient import TestClient
        from main import app
        with TestClient(app) as client:
            payload = {"sql": "SELECT COUNT(*) FROM work.work_items"}
            self.assertEqual(client.post("/api/agent3/sql/execute", json=payload).status_code, 401)
            client.post("/api/demo/login", json={"user_id": ADMIN})
            response = client.post("/api/agent3/sql/execute", json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["rows"], [[89]])
            self.assertEqual(client.post("/api/agent3/sql/execute", json={**payload, "actor_id": ADMIN}).status_code, 422)

    def test_tools_and_cache(self):
        tools = build_analytics_tools(actor_id=ADMIN, organisation_id="org-phase2-demo")
        self.assertEqual(len(tools), 6)
        schema_snapshot(refresh=True)
        with patch("services.analytics.schema_cache.discover_schema", side_effect=AssertionError("cache missed")):
            self.assertEqual(inspect_table("work.work_items")["table"], "work_items")
        with self.assertRaises(ValueError):
            inspect_table("people.auth_tokens")
        self.assertTrue(json.loads(tools[4](sql="SELECT COUNT(*) FROM work.work_items"))["valid"])
        self.assertEqual(json.loads(tools[5](sql="SELECT COUNT(*) FROM work.work_items"))["rows"], [[89]])


if __name__ == "__main__":
    unittest.main()
