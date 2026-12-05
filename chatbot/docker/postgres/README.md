# Local Agent 3A PostgreSQL

This Compose setup creates a separate PostgreSQL 16 container on `127.0.0.1:15432`, installs the 40-table reference baseline, imports the bundled Phase 2 rows, and creates `acuityflow_analytics`. The analytics role has schema visibility through `REFERENCES` grants on the approved people/work tables. It has no `SELECT` privilege on business rows.

The baseline SQL is extracted from the supplied reference document by `scripts/extract_phase2_ddl.ps1`. The duplicate hardening appendix is not replayed in full; its membership section is applied because the seed requires `unit_kind`. The source describes the DDL as proposed. This local setup was started and checked on 2026-12-05: 40 tables, 89 work items, 15 users, and 75 sprint memberships. A second seed run inserted no new rows.

## Start in Ubuntu WSL

Use the Docker engine already available in Ubuntu. In the repository root at `/mnt/c/Users/sairahul.gogikar/Videos/Agents`, add these values to the ignored `.env` with two different strong passwords:

```dotenv
LOCAL_POSTGRES_PASSWORD=replace-with-strong-local-admin-password
ANALYTICS_DB_PASSWORD=replace-with-different-strong-analytics-password
ANALYTICS_DB_HOST=127.0.0.1
ANALYTICS_DB_PORT=15432
ANALYTICS_DB_NAME=acuityflow
ANALYTICS_DB_USERNAME=acuityflow_analytics
ANALYTICS_DISCOVERY_SCHEMAS=people,work
```

Then run:

```sh
docker compose up --build -d postgres
docker compose run --rm seed
docker compose exec postgres psql -U postgres -d acuityflow -c "SELECT count(*) FROM information_schema.tables WHERE table_schema IN ('people','work','integration','review','intelligence','ops')"
docker compose exec postgres psql -U postgres -d acuityflow -c "SELECT count(*) FROM work.work_items"
```

The expected schema contains 40 tables, and the seed manifest records 89 Jira tickets. The schema discovery endpoint can then use the analytics role. The analytics role cannot query rows; later Agent 3 execution requires separate authorization and grants.

In Ubuntu 22.04.5, the repository is at `/mnt/c/Users/sairahul.gogikar/Videos/Agents`. The backend dependencies are installed in `/home/sairahul/.venvs/acuityflow` because a virtual environment on the mounted Windows filesystem was slow. The Agents backend was checked on port 8010 with:

```sh
cd /mnt/c/Users/sairahul.gogikar/Videos/Agents
PYTHONPATH=. /home/sairahul/.venvs/acuityflow/bin/python scripts/check_agent3a.py
/home/sairahul/.venvs/acuityflow/bin/uvicorn main:app --host 127.0.0.1 --port 8010
```

`scripts/verify_agent3a.sql` checks the physical tables, key row counts, and analytics role permissions. Run it from the repository root with `docker compose exec -T postgres psql -U postgres -d acuityflow -f /dev/stdin < scripts/verify_agent3a.sql`.

If the container reports a SQL or import error, inspect `docker compose logs postgres` and the `seed` output. Do not delete the volume to hide a failed migration; fix the underlying statement and recreate only a disposable local database.
