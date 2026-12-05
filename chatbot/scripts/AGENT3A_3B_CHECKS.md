# Run 3A and 3B independently

Use Ubuntu 22.04.5. The repo is mounted at `/mnt/c/Users/sairahul.gogikar/Videos/Agents`. Start the local database with `docker compose up -d postgres` from that directory if needed. The ignored `.env` holds the local database credentials.

## 3A: physical database and discovery

```sh
cd /mnt/c/Users/sairahul.gogikar/Videos/Agents
docker compose ps postgres
docker compose exec -T postgres psql -U postgres -d acuityflow -f /dev/stdin < scripts/verify_agent3a.sql
PYTHONPATH=. /home/sairahul/.venvs/acuityflow/bin/python scripts/check_agent3a.py
```

Expected: healthy PostgreSQL, 40 physical tables, 89 work items, 15 users, 75 sprint memberships, no `SELECT` privilege for the analytics role, and read-only discovery of 11 approved tables (7 delivery, 4 workforce). `views: 0` and comment counts of zero reflect the current physical schema; the discovery code supports views/comments when approved objects contain them.

## 3B: semantic catalog

```sh
cd /mnt/c/Users/sairahul.gogikar/Videos/Agents
PYTHONPATH=. /home/sairahul/.venvs/acuityflow/bin/python scripts/validate_data_catalog.py
PYTHONPATH=. /home/sairahul/.venvs/acuityflow/bin/python scripts/check_agent3b_api.py
```

Expected: `valid: true`, zero errors, 11 tables, 2 domains, 7 metrics, and `3B API: PASS`. The API check covers admin access, denied unauthenticated/non-admin access, table grain, relationships, search, restricted table lookup, and deliberately undefined metrics such as historical sprint completion and direct-report count. These commands do not run an analytics agent or generated SQL.
