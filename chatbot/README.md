# AcuityFlow Agent Workbench

A FastAPI app with a unified Agent 1 chat and independent Agent 2, 3, and 4 tabs. Agent 1 invokes Agent 2 for PostgreSQL-snapshot document evidence, Agent 3 for authorized live SQL analytics, and Agent 4 for conversation and capabilities. Agent 5 normalizes specialist results and applies the configured evidence authority before the final Agent 1 response is saved.

The native React app has **Workspace → Chat** for questions about the signed-in user's selected project. It uses the native API and live PostgreSQL. This workbench remains available separately for the demo agents and their S3 Knowledge Base. See the [PostgreSQL, S3, and Bedrock integration notes](docs/S3_KNOWLEDGE_INGESTION_SPEC.md#integration-with-main) for native Knowledge Base deployment.

## Structure

```text
agents/           Strands agent definitions and routing
frontend/         Unified Agent 1 chat and standalone agent tabs
memory/           AgentCore raw history and application session state
prompts/          Versioned agent instructions
schemas/          Validated input/output models
services/         Demo project scope and fixture evidence
services/analytics/ PostgreSQL connection and schema discovery (Agent 3A)
tools/            Agent 2 retrieval tools
config.py         AWS and application settings
main.py           FastAPI endpoints
```

## Setup

Python 3.11+ is required. Create a virtual environment, install dependencies, and start the app:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload
```

Start Uvicorn from `chatbot/`. Add `--host 127.0.0.1 --port 8010` when the main API already uses port 8000. The first page is the no-password demo profile selector. Choosing a profile opens `/workbench` with the Agent 1, 2, 3, and 4 tabs.

## AWS configuration

The app loads `chatbot/.env` when present and otherwise loads the repository's `.env.chatbot`. Both paths are ignored by Git. The app defaults to AWS profile `hackathon`, region `ap-southeast-2`, and Bedrock model `amazon.nova-pro-v1:0`. The named profile is preferred when configured. The configured `ACCESS_KEY` and `SECRET_KEY` provide a fallback. From `chatbot/`, use `docker compose --env-file ../.env.chatbot` for demo database commands when using the repository-level file.

For Agent 2's AWS Knowledge Base mode, set `BEDROCK_KNOWLEDGE_BASE_ID` and `ACUITYFLOW_S3_BUCKET` in `.env`. The retrieval code fixes every request to the selected authorized project before invoking Bedrock. `get_document` reads only a stable document key under that project's delivery prefix. The active local snapshot is derived from PostgreSQL and supports exact document lookup. Agent responses use the configured Bedrock generation model.

The Knowledge Base data source is pinned to the versioned `knowledge/v1/organisations/org-demo/delivery/postgres/<dataset>/_index/` prefix. `scripts/publish_postgres_knowledge.py` stages and publishes delivery-only documents from the current PostgreSQL seed; `scripts/index_postgres_passages.py` writes bounded passages for S3 Vectors; `scripts/verify_postgres_knowledge.py` verifies ingestion and old-data exclusion before activating the matching local snapshot. Full documents remain at stable manifest keys for exact fetch and hash verification. No credentials, raw attachments, reviews, or appraisal records are indexed. Current project membership is checked in PostgreSQL before retrieval, and contributor results are filtered by assignee metadata.

The profile picker reads `data_seed_bundle/data/phase2_rows.json` (`people.users`, `people.user_roles`, `people.org_units`, `people.memberships`, and `people.projects`). People are grouped by department/team. The seed defines application roles, not HR designations or a direct reporting-manager relation; the badge beside each name is the app role (Admin, Manager, or Employee). No job title or reporting line is invented.

The no-password profile selector is a demo persona switch, not real authentication. A random HttpOnly, SameSite cookie identifies the selected profile for 12 hours; the session map is process-local and is cleared on restart. Agent endpoints derive identity from this server-side session, not from actor IDs posted by the browser. This is an isolated local demo pattern, not production authentication and not yet suitable for multi-worker deployment. AgentCore Memory/session ownership is implemented for Agent 1 and standalone Agent 4, with separate channel histories.

Agents 2 and 3 share the canonical Phase 2 PostgreSQL UUIDs. Agent 2 uses a verified snapshot of that database for document lookup and the current Knowledge Base for semantic retrieval. Agent 3 queries the live database under a restricted role. The older eight-user S3 documents are excluded from the active data source and returned zero hits in the cutover check.

Example non-secret settings:

```dotenv
AWS_PROFILE=hackathon
AWS_REGION=ap-southeast-2
BEDROCK_MODEL_ID=amazon.nova-pro-v1:0
BEDROCK_KNOWLEDGE_BASE_ID=your-knowledge-base-id
ACUITYFLOW_S3_BUCKET=your-private-demo-bucket
BEDROCK_VECTOR_STORE=s3_vectors
AGENTCORE_MEMORY_ID=your-agentcore-memory-id
APP_HOST=127.0.0.1
APP_PORT=8000
```

`GET /api/demo/users` returns the synthetic hierarchy used by the landing page. `POST /api/demo/login` accepts a selected seed `user_id` and establishes a demo session; `POST /api/demo/logout` clears it. All agent routes derive identity from the session cookie. Knowledge requests accept `query` and an authorized `project_id`, not a caller-supplied employee ID.

Agent 1 chat routes: `GET/POST /api/agent1/conversations` and `GET/POST /api/agent1/conversations/{conversation_id}/messages`. Agent 1 routes knowledge requests to Agent 2, live numerical questions to Agent 3, and conversation/capability questions to Agent 4. Mixed questions can invoke both Agents 2 and 3. Agent 1 chat history uses its own channel and is isolated from the standalone Agent 4 conversation list.

## Agent 3A — PostgreSQL foundation

The **Agent 3** tab includes a standalone analytics chat backed by 3A–3D. `GET /api/agent3/schema/status` reports whether discovery is ready; admin-only `POST /api/agent3/schema/discover` lists metadata for configured schemas: tables/views, columns, comments, primary/unique/foreign/check constraints. Discovery reads metadata only. PostgreSQL access runs inside a read-only transaction with short connection/statement timeouts. Schema names are bound as parameters and limited to `ANALYTICS_DISCOVERY_SCHEMAS`.

Configure `ANALYTICS_DATABASE_URL` or the separate `HOST`, `PORT`, `DATABASE`, `USERNAME`, and `PASSWORD` fields, plus `ANALYTICS_DISCOVERY_SCHEMAS`, in the ignored `.env` after confirming the actual database and approved schemas. Use a dedicated database role with only the required metadata access; do not use an application-owner or superuser account. Never commit connection settings. Install the PostgreSQL driver with `pip install -r requirements.txt`.

The local Docker setup is documented in [docker/postgres/README.md](docker/postgres/README.md). It runs PostgreSQL 16 from Ubuntu WSL on `127.0.0.1:15432`, creates the 40-table Phase 2 baseline, imports the bundled seed, and provisions `acuityflow_analytics` with metadata visibility but no row-read privilege. On 2026-12-05, the schema inventory returned 11 approved people/work tables using that role, 40 physical tables were present, and the seed importer was idempotent. The Agents backend was checked on port 8010 from `/mnt/c/Users/sairahul.gogikar/Videos/Agents`; port 8001 belongs to another Ubuntu application.

## Agent 3B — semantic catalog

The repository catalog documents the 11 approved tables, business domains, row grains, relationship cardinality, current status mapping, and metric definitions. Historical sprint completion, carryover, and employee effort attribution are marked undefined because the supplied seed lacks verified history or attribution. The catalog has standalone admin-only read endpoints under `/api/agent3/catalog/` and a live validator that checks table names and physical foreign keys. See [the independent 3A and 3B checks](scripts/AGENT3A_3B_CHECKS.md).

## Agent 3C and 3D — tools and safe SQL

Six Strands tools are available through `tools.analytics_tools.build_analytics_tools`, with server-bound identity, cached schema discovery, catalog lookup, SQL validation, and bounded execution. A separate `acuityflow_query` role has column grants and PostgreSQL RLS for the four delivery tables listed in `config/analytics_query_tables.json`. Authenticated demo sessions can use `/api/agent3/sql/validate` and `/api/agent3/sql/execute`; request bodies accept only `sql`. Standalone Agent 3 chat is at `/api/agent3/chat`, and Agent 1 invokes the same Agent 3 block. See [setup, supported SQL, limits, and live tests](scripts/AGENT3C_3D_CHECKS.md).

## Agent 5A and 5B — response contracts and evidence authority

Agent 5 runs as a backend quality gate inside Agent 1. Adapters in `services/response/output_normalizer.py` convert Agent 2 findings and returned document sources, Agent 3 SQL rows, and Agent 4 responses into `schemas/agent5.py` contracts. Agent 5 rechecks the project scope of knowledge results, keeps only source IDs actually returned by Agent 2, rejects analytics output that claims an executed query without auditable SQL rows, and preserves partial specialist failures. It adds no Bedrock call. Ordinary Agent 4 responses pass through the same backend renderer without an Agent 5 LLM invocation.

`config/evidence_authority.json` defines which source is authoritative for each fact type. The loader enforces critical PostgreSQL and authorization ownership in Python, so a JSON edit cannot silently make the Knowledge Base authoritative for live ticket counts or permissions. Historical status is marked unavailable in the current seed, and blocker explanations cannot be inferred. This implements 5A/5B and the Agent 1 handoff; semantic conflict reconciliation, claim validation, and LLM synthesis are later Agent 5 blocks.

## AgentCore conversations — Agent 1 and standalone Agent 4

Agent 1 and standalone Agent 4 each have separate per-user conversation lists and distinct channel ownership in `instance/acuityflow_conversations.sqlite3`. Agent 1 chat is the integrated experience; Agents 2, 3, and 4 retain standalone tabs. Raw messages for both Agent 1 and Agent 4 chat experiences are stored in the dedicated short-term-only AgentCore Memory resource configured by `AGENTCORE_MEMORY_ID`. AgentCore uses `actorId=org-phase2-demo-user-<Phase 2 user UUID>`, each conversation ID as `sessionId`, 30-day raw event retention, and no long-term strategies. The selected chat gets the last 20 messages plus its own structured state. Ownership and state stay in local SQLite because this demo has no application database yet; this file is ignored by Git. Use the `hackathon` AWS profile and `ap-southeast-2` region.

4C stores a versioned `conversation_state` with validated project, employee, sprint, and ticket IDs, a deterministic intent label, the last executed agent, pending clarification, and source IDs. IDs are resolved against the active PostgreSQL snapshot and rechecked against current database permissions before retrieval or analytics execution. Follow-ups retain context, while a new topic clears stale entities. In Agent 1, source IDs come from actual Agent 2 retrieval results. AgentCore Memory short-term ingestion, retrieval, and storage are metered by data volume, so usage can incur AWS charges.

Run tests with `python -m unittest discover -s tests -v` from `chatbot/`. The full suite expects a seeded demo PostgreSQL instance, the restricted query role, and a local demo snapshot. The `.env.chatbot` supplies configuration and credentials. The matching runtime snapshot and manifest are separate artifacts under `instance/postgres_knowledge/`.
