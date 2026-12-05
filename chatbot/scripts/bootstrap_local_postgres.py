"""Load the bundled fixture and provision a metadata-only Agent 3 role."""
import os
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg import sql


ROOT = Path(__file__).resolve().parents[1]
IMPORTER = ROOT / "data_seed_bundle" / "code" / "import_postgres.py"
APPROVED = (
    "people.org_units", "people.users", "people.projects", "people.memberships",
    "work.sprints", "work.work_items", "work.work_assignments",
    "work.sprint_items", "work.work_comments", "work.work_links", "work.work_entries",
)


def main() -> None:
    dsn = os.environ["PHASE2_SEED_DSN"]
    password = os.environ["ANALYTICS_DB_PASSWORD"]
    subprocess.run([sys.executable, str(IMPORTER), "--confirm-db-name", "acuityflow", "--apply"], check=True)
    with psycopg.connect(dsn, connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'acuityflow_analytics'")
            if cur.fetchone() is None:
                cur.execute("CREATE ROLE acuityflow_analytics LOGIN NOINHERIT")
            cur.execute(sql.SQL("ALTER ROLE acuityflow_analytics NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD {}").format(sql.Literal(password)))
            cur.execute("GRANT CONNECT ON DATABASE acuityflow TO acuityflow_analytics")
            for schema in ("people", "work"):
                cur.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO acuityflow_analytics").format(sql.Identifier(schema)))
            for qualified in APPROVED:
                schema, table = qualified.split(".")
                cur.execute(sql.SQL("GRANT REFERENCES ON TABLE {} TO acuityflow_analytics").format(sql.Identifier(schema, table)))
    print("Seed imported and metadata-only analytics role configured.")


if __name__ == "__main__":
    main()
