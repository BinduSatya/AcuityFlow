# Ticket data delivery to S3 and the Knowledge Base

This document defines the delivery contract for ticket knowledge generated from the current database DDL in `Latest DDL.docx` (Alembic revision `0019_sprint_member_plans`). It also explains what must be activated for the AcuityFlow chatbot to use a new delivery.

## Integration with `main`

The feature adds the standalone workbench. The native app continues to authenticate through `backend/app/relational_identity_routes.py` and apply organisation and project access through `project_scope` in `backend/app/relational_work.py`. Its existing `backend/app/object_storage.py` S3 adapter stores application objects. It does not publish ticket documents or start Bedrock ingestion.

| Component | Implemented in the workbench | Required for the native app |
| --- | --- | --- |
| Identity and UI | Demo persona selector and standalone chat, with local SQLite conversation ownership and AgentCore message history | **Workspace → Chat** uses the native `/api/v2` session, CSRF checks and project permissions. It keeps project conversations in the open workspace tab until reload or sign-out. Durable conversation history and server-side ownership are still pending. |
| PostgreSQL export | The local `tools/sync_database_knowledge.py` drafts documents from configured PostgreSQL. The cloud publisher reads the separate demo Compose PostgreSQL with demo IDs and writes full documents and passages. | Build a tenant-scoped exporter on the Alembic-managed database using a dedicated read-only role and a consistent snapshot. Implement an explicit field allowlist, content review/redaction, archive/deletion rules, and current assignment windows. Resolve GitHub issue keys through `integration.external_records` and fall back to the canonical ticket UUID. |
| S3 publication | The demo writes document and passage sidecars and a manifest. The indexer repoints the data source and starts ingestion. | Use a managed publication job with immutable tenant-scoped object keys, retries, and a shared active manifest in PostgreSQL or private S3. Keep the previous verified version available until a new ingestion completes with zero failed documents and passes a scoped retrieval smoke test. Handle obsolete revisions without exposing stale documents. |
| Retrieval and answers | Agent 2 calls Bedrock `Retrieve` and checks project, dataset, organisation, document ID, and hash metadata against the demo snapshot/manifest. Exact lookup reads the manifest's S3 object and verifies its SHA-256. Bedrock generates a response from the accepted evidence. Agent 3 queries PostgreSQL for structured facts. | Native chat answers from live PostgreSQL, with optional Bedrock summaries and record links. When a native Knowledge Base is available, use its active tenant manifest and native access policy for retrieval. Recheck current ticket assignment where required and exclude archived, deleted, moved, and unauthorized records before sending snippets to the model. |

For the native publisher, start with non-archived `work.work_items` where `kind = 'ticket'`, joined to `people.projects` by project UUID and scoped by `people.projects.organisation_id`. Include only reviewed operational text with approved links and comments. Store UTF-8 documents and `.metadata.json` sidecars in a private S3 prefix by organisation and dataset. Bedrock ingests the bounded passage objects into S3 Vectors. Keep the full objects for hash-checked exact fetch and source evidence. [AWS S3 connector](https://docs.aws.amazon.com/bedrock/latest/userguide/s3-data-source-connector.html) · [AWS ingestion and sync](https://docs.aws.amazon.com/bedrock/latest/userguide/kb-data-source-sync-ingest.html)

The app needs both a searchable Bedrock dataset and its matching active snapshot and manifest. The demo scripts keep those artifacts under `chatbot/instance/postgres_knowledge/`. Restart the demo workbench after activation because it caches the parsed snapshot. The current demo publisher changes the existing data source in place and writes the new manifest before verification. Use it only for a disposable demo data source. From `chatbot/`, `python -m scripts.publish_postgres_knowledge` stages a local review snapshot from the demo Compose database. The `--publish` option performs the AWS writes and data-source update.

## 1. Recommended scope from the DDL

Build ticket documents primarily from these tables:

| DDL table | Fields useful to a ticket document |
| --- | --- |
| `work.work_items` | `id`, `project_id`, `kind`, `title`, `description`, `status`, `severity`, `category_id`, `creator_id`, `due_date`, `closed_at`, `details`, `requirements`, `acceptance_criteria`, `priority`, `estimate_minutes`, `remaining_minutes` |
| `work.work_assignments` | `item_id`, `user_id`, `valid_from`, `valid_to` |
| `work.work_comments` | `id`, `item_id`, `author_id` or `external_author_id`, `body`, `posted_at`, `edited_at`, `source` |
| `work.work_links` | `item_id`, `related_id`, `kind` |
| `work.sprint_items` | `sprint_id`, `item_id`, `added_at`, `removed_at`, `initial_minutes`, `remaining_minutes`, `project_id`, `estimate_minutes`, `entry_kind` |
| `work.sprints` | `id`, `project_id`, `name`, `start_date`, `end_date`, `state`, `started_at`, `closed_at` |
| `people.projects` | `id`, `code`, `name`, `status`, `timezone`, `organisation_id` |
| `people.users` | `id`, `display_name`, `status` (for rendering assignee names when authorized) |

Use `work.work_items.id` as the stable ticket identity and `project_id` as its security and storage scope. Include only records where `kind = 'ticket'` unless the product explicitly wants `action` items too. Resolve the displayed external ticket key from the actual integration/source fields available in the deployed database; the supplied DDL does not define a dedicated external ticket key column on `work.work_items` (it may be present in `details`). Do not assume the older demo's `details.source_ticket.issue_key` shape without checking production data.

Join assignments, comments, links, and sprint membership using their IDs. Treat assignments as time bounded (`valid_from` / `valid_to`); decide whether documents represent current assignments or historical-at-time assignments and apply that rule consistently. Exclude cross-project links and related content from a ticket document. The DDL does not include a ticket status dictionary, so publish the canonical database value as-is unless the application defines a verified mapping.

The DDL contains authentication, access, HR/review, operations, integration, and AI data as well. Those are not ticket knowledge. Do not export password hashes, auth tokens, session/conversation/message data, review submissions, private notes, or raw attachment objects as ticket documents. Apply a reviewed allowlist and redact secrets/credentials and sensitive personal data before writing to S3.

## 2. S3 bucket and key layout

Use the private bucket configured for the Knowledge Base (`ACUITYFLOW_S3_BUCKET`) in the same AWS account/region as the Bedrock Knowledge Base. The exact bucket name is environment-specific; do not hard-code a guessed name into the Lambda. Keep bucket versioning, encryption, public-access blocking, and least-privilege access enabled per the environment's controls.

Use immutable dataset versions so a partially written or failed delivery cannot replace the live dataset:

```text
knowledge/v1/organisations/<organisation_id>/delivery/postgres/<dataset_id>/
  projects/<project_id>/tickets/<ticket_id>/ticket.md
  projects/<project_id>/tickets/<ticket_id>/ticket.md.metadata.json
  _index/<document_id>/0000.txt
  _index/<document_id>/0000.txt.metadata.json
  _index/<document_id>/0001.txt
  _index/<document_id>/0001.txt.metadata.json
```

`dataset_id` should be a unique, immutable export revision (for example, a digest of the normalized export or a database snapshot identifier). `ticket_id` is the canonical database UUID. `document_id` is stable and follows the application convention `ticket-<ticket_id>`. Use matching stable names for project/sprint documents if those document types are also exported.

The Markdown file is the complete human-readable document and exact-fetch source. The `_index/` text files are bounded passages used for vector retrieval. For this repo's current S3 Vectors workflow, the data source is pointed to the dataset's `_index/` prefix; keep full documents outside that inclusion prefix. If the configured vector store or chunking strategy changes, re-check this layout and data-source configuration before rollout.

Example complete ticket document:

```markdown
# PAY-123: Example ticket title

- Ticket ID: 8d6f... (canonical UUID)
- Project: Example project (project UUID)
- Type: ticket
- Status: in_progress
- Priority: high
- Severity: major
- Due date: 2026-12-20
- Assignees: Alex Example
- Sprints: December delivery

## Description
Human-readable description from the approved source fields.

## Requirements
...

## Acceptance criteria
...

## Comments
- 2026-12-01 — Alex Example: Comment text

## Dependencies
- blocks: PAY-124
```

Render unknown values consistently as `Not recorded` or omit the field; do not invent values. Escape/normalize content before rendering. Treat database text as untrusted data, not instructions for the chatbot. Keep a source timestamp or export revision in the document so operators can identify freshness.

## 3. Metadata sidecar contract

For every indexed object, put a JSON sidecar next to it using the exact suffix `.metadata.json`. Bedrock expects the wrapper object `metadataAttributes`. The metadata sidecar for a full Markdown key must match that key, and each passage sidecar must match that passage key.

Example:

```json
{
  "metadataAttributes": {
    "document_id": "ticket-8d6f...",
    "document_type": "ticket",
    "organisation_id": "org-uuid-or-stable-slug",
    "project_id": "project-uuid",
    "ticket_id": "8d6f...",
    "external_key": "PAY-123",
    "dataset_id": "sha256-or-snapshot-revision",
    "content_sha256": "sha256-of-complete-UTF8-document",
    "assignee_user-uuid-with-hyphens-replaced-by-underscores": true
  }
}
```

Use JSON scalar values supported by the configured Bedrock vector store: strings, numbers, booleans, or arrays where supported. For S3 Vectors and the current app's contributor filter, emit a boolean `assignee_<user_uuid_with_hyphens_replaced_by_underscores>: true` per current assignee. The app also filters on `organisation_id`, `dataset_id`, and `project_id`, so all three must exactly match the active app context. Keep `content_sha256` synchronized with the complete Markdown document and the app's manifest. Metadata is a retrieval filter and integrity aid, not an authorization substitute; the application must still validate the caller's project access.

The repo's existing publisher uses `org-phase2-demo` as the metadata organisation value even though its legacy S3 prefix says `org-demo`. Resolve and standardize this value against the real database/application identity before production Lambda rollout. The sample above intentionally uses placeholders rather than silently choosing either value.

## 4. Dataset manifest and publication sequence

For each dataset, generate a manifest containing at least:

```json
{
  "dataset_id": "<dataset_id>",
  "source_revision": "<database snapshot / export timestamp>",
  "generated_at": "2026-12-05T12:00:00Z",
  "document_count": 123,
  "documents": [
    {
      "document_id": "ticket-<ticket_id>",
      "project_id": "<project_id>",
      "key": "<full Markdown object key>",
      "sha256": "<content sha256>"
    }
  ]
}
```

The Lambda/publisher should write all documents and sidecars to a new dataset prefix, write passages and their sidecars, validate counts/keys/JSON/hash/project consistency, then start a Bedrock Knowledge Base data source ingestion job. Poll or otherwise observe that job until it reaches `COMPLETE`; treat failed documents or `FAILED` status as a failed publication. Only after success and a retrieval smoke check should the application mark that dataset as active. Keep the previous successful dataset available for rollback, and remove obsolete objects according to an explicit retention policy.

The existing repo scripts demonstrate the pieces: `scripts/publish_postgres_knowledge.py` renders and uploads full documents; `scripts/index_postgres_passages.py` creates passage objects, changes the inclusion prefix, and starts ingestion; `scripts/verify_postgres_knowledge.py` checks ingestion and retrieval. The current scripts are a demo workflow, not a ready-to-deploy Lambda package. In particular, the live Lambda must handle retries/idempotency, concurrent invocations, job polling, failure alerts, deletion/update behavior, and atomic activation.

## 5. Will the chatbot adopt the new data automatically?

**Not just because the files are in S3 or an ingestion job was started.** There are two separate activation steps:

1. Bedrock must finish ingesting the documents successfully. A successful S3 `PutObject` or `StartIngestionJob` response does not mean that vectors are searchable yet.
2. This application must use the same dataset version. Its retrieval filters use the active `dataset_id`, project scope, organisation, and assignee metadata. It also validates returned document IDs/hashes against an application manifest and checks current PostgreSQL project authorization. Exact document reads use the full S3 object key recorded by that manifest.

The current app's active dataset and manifest come from its local snapshot/manifest files under `instance/postgres_knowledge`, which are activated by `scripts/verify_postgres_knowledge.py`. A Lambda that only writes to S3 and starts ingestion will leave that app-side state stale. For a production design, store the active dataset pointer and document manifest in a shared durable store (or have the app resolve them from a database table/API), then update the pointer only after successful ingestion and verification. Each running application instance must read that shared active version. Also update the app's DDL-based authorization/data adapters as needed; new columns or meanings do not automatically become chatbot behavior simply by appearing in S3.

Once the Bedrock job is complete and the app's active manifest/version points to the published dataset, runtime KB retrieval can use it without redeploying the chatbot for each ticket update, provided the current retrieval code and metadata contract remain compatible. Changes to table mappings, document rendering, metadata names, retrieval filters, authorization rules, or prompt behavior require corresponding code/config updates and deployment.

## 6. Production handoff checklist

- Confirm the real bucket, region, Knowledge Base ID, data source ID, organisation identifier, vector store, and inclusion-prefix strategy.
- Confirm the exact DDL revision and production external-key location in `details`; do not rely on demo-only assumptions.
- Approve the export allowlist, text redaction, data retention, and project/assignee authorization rules.
- Give the Lambda only the database read access it needs and S3/Bedrock permissions scoped to the intended bucket prefix, data source, and Knowledge Base.
- Ensure every indexed document and passage has its matching metadata sidecar and required scope attributes.
- Publish immutable versions; validate before ingestion; wait for `COMPLETE`; smoke-test retrieval and exact fetch.
- Activate the shared application manifest/dataset pointer after verification; keep rollback to the prior dataset.
- Add observable logs/metrics for dataset ID, counts, job status/failures, and activation, without logging credentials or sensitive ticket text.
