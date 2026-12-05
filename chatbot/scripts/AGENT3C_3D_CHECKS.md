# Agent 3C and 3D: independent tools and safe execution

These blocks follow sections 7 and 8 of the supplied brief. They are not connected to Agent 1 or an analytics LLM yet.

## Setup in Ubuntu

```sh
cd /mnt/c/Users/sairahul.gogikar/Videos/Agents
/home/sairahul/.venvs/acuityflow/bin/pip install -r requirements.txt
/home/sairahul/.venvs/acuityflow/bin/python -m scripts.setup_agent3d
```

The setup applies `docker/postgres/03-query-security.sql` to the local Compose database and creates a separate query password in the selected private env file (`chatbot/.env` or `.env.chatbot` at the repository root). Running it again rotates that password. Restart the workbench afterwards. The existing 3A metadata role retains metadata-only access.

## Test

```sh
PYTHONPATH=. /home/sairahul/.venvs/acuityflow/bin/python -m unittest discover -s tests -p test_agent3cd.py -v
```

Tests use the local database and compare the seeded admin ticket count to 89. They cover parser attacks, restricted columns, database row policies with and without context, unknown users/organisations, cross-project queries, result limits, payload limits, cost rejection, timeout enforcement, cache behavior, six Strands tools, and HTTP identity spoofing. No LLM calls are made.

## 3C tools

`tools.analytics_tools.build_analytics_tools(actor_id=..., organisation_id=...)` returns six decorated Strands tools. The backend supplies those identity arguments; the model-facing tool schemas accept only the question, table, metric, or SQL. The future Agent can register the returned list with `Agent(tools=...)`.

The technical schema cache has a 60-second TTL, copies returned values, and invalidates when the approved table policy changes. Call `schema_snapshot(refresh=True)` after migrations. Permissions are checked live by PostgreSQL on every query and are never cached.

## 3D query contract

Use a logged-in demo session with `POST /api/agent3/sql/validate` or `POST /api/agent3/sql/execute`, body `{"sql":"SELECT status, COUNT(*) FROM work.work_items GROUP BY status"}`. Request bodies cannot supply actor, organisation, or project permissions. The execution route always revalidates SQL.

The initial SQL subset accepts a single SELECT, aggregates, explicit joins, predicates, grouping, ordering, and LIMIT. It rejects CTEs, subqueries, UNION, casts, arbitrary functions, DML/DDL, wildcards except COUNT(*), and non-approved columns. Unsupported constructs fail closed. This is deliberately narrower than general PostgreSQL SQL.

The query role can read only the columns listed in `config/analytics_query_tables.json`, covering work items, sprints, sprint memberships, and assignments. It cannot read people profiles, comments, appraisals, integration payloads, or authentication tables. RLS checks the current active user's current project memberships, with a database ADMIN exception, at execution time. Project members can read this approved delivery surface for their projects. The deployment is single-company (`org-phase2-demo`); another organisation is rejected by the backend and database policy. It is not a multi-tenant deployment.

Limits: 16,000 SQL characters, 250 AST nodes, four table references, 200 result rows, 256 KiB serialized row payload, 3-second statement timeout, 1-second lock timeout, and a 100,000 estimated plan-cost ceiling. PostgreSQL estimates can be inaccurate; the timeout remains mandatory. A full 200-row response reports `may_be_truncated`.

The persona selector remains demo authentication. Production use requires real authentication before binding the query identity. Unknown effort placeholders and historical metrics retain the 3B caveats; successful SQL is not proof that a business metric is defined.
