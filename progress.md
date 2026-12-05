# Progress

- Reviewed current progress, audit, API, data, migration, provider, frontend route, and demo docs.
- Compared all local and remote-tracking branch tips with `main`; all listed remote refs are merged ancestors.
- Identified stale/conflicting docs and grouped remaining work with blockers in `findings.md`.
- No tests run; this was a docs and Git metadata review.

- Located and extracted the DOCX and three XLSX workbooks. `python-docx` was absent; DOCX text was read directly from OpenXML, while XLSX content was extracted via `openpyxl`.
- Started requirement reconciliation using the handbook rather than relying only on repository status summaries.
- Read the full handbook and all sheets in the three XLSX files. Extracted requirement tiers, acceptance gates, spreadsheet fields and Rishendra's RIS-01–RIS-06 ownership.
- Reconciled assigned work against current implementation summaries and separated P0 demo completion/verification from P1/full-product requirements and named cross-team blockers.
- Completed the updated actionable backlog in `findings.md`; no tests were run.

- Created branch `rishendra/complete-prd-work`; the sandbox required escalation to write Git metadata.
- Started three delegated, non-editing audits: RIS-01–03, RIS-04–06, and PRD/workbook documentation coverage.
- Audits found response schemas/security absent from the OpenAPI document; actual GitHub write/create unsupported; worklog editing absent; and closure/report/review acceptance issues.
- Frontend role test passes. Backend full-suite collection initially failed because the current Python lacks `python-docx`; installed `python-docx` and `reportlab` into `/tmp/acf-test-deps` after approved network escalation, to run tests without changing repo dependencies.
- Delegated code work now covers report role scoping, required review narrative validation, sprint closure outcomes/history, GitHub write support, and OpenAPI contract generation. Product requirements and frontend route documentation have been updated on the branch.
- Implemented worklog revision service and PATCH route with optimistic version checks, append-only superseding records, WORK/PR categories, active-revision listing, audit/evidence, and active-only sprint burned-hour aggregates. Added a regression scenario covering edit, stale write, list, sprint total and manual ticket audit history.
- Added JSON error envelopes for origin/CSRF rejects and documented HashRouter, PRD scope, and workbook-to-domain mapping. Sprint/report/review regressions from agents are under validation.

## Final branch work
- Added named OpenAPI success projections for all 116 operations, security/error/file schemas, and a generated `docs/openapi.json`. Added contract tests against live local response shapes.
- Implemented opt-in GitHub issue create/update with verified employee account, current collaborator permission, idempotency and ambiguous-result reconciliation. Added manual ticket create event/audit records and allowed the browser idempotency header through CORS.
- Added append-only editable worklog revisions and history; active-only work totals; closure snapshots with separate completed, dropped, held and spillover outcomes; project-scoped report facts; required review narrative validation; and retrospective action assignment, status history, scoped counts and project-local timing.
- Updated the API, provider, backend, frontend-route and PRD/workbook documentation with implementation evidence and named blockers.
- Full backend suite passed: 90 tests in 141.09 seconds, including the P0 API handoff through private export across a runtime restart. `ruff check app tests`, format checks for 18 changed Python files, and `git diff --check` passed. The repo-wide format check still flags untouched `backend/tests/test_core.py`.
- The branch remains a JSON-store prototype. Live GitHub signoff, PostgreSQL/multi-tenant migration, shared worker/Compose and email preview, frontend workflow integration, and Bedrock/review contract sign-off still require the named owners and environment.

## PostgreSQL deployment

- Extracted and reordered the 40-table DDL, hardening constraints, and RBAC seed into Alembic.
- Added the PostgreSQL-backed demo store and non-root API/worker deployment, with a single PostgreSQL container and a separate migration login.
- Built the backend image and brought up the isolated verification stack. Compose reported PostgreSQL and API healthy, migration exited successfully, and the worker started.
- Verified 40 tables across six schemas, all three extensions, the seeded RBAC matrix and restricted runtime grants on PostgreSQL 16.16.
- Upgraded, downgraded to base, and re-upgraded a separate disposable database. Direct SQL rejected department overlap, cross-project sprint links, self-approval, draft publication pointers, and mutation of a publication.
- Logged in over HTTP and reused the session after restarting the API. Two separate connection pools preserved 12 concurrent writes and rolled back an interrupted transaction.
- Rebuilt the final backend image and verified a Compose startup against the existing test volumes. Retention and reset tests passed on the final image, and the disposable Compose resources were removed.
- The full backend suite passed in Docker with 90 tests. Ruff lint and formatting for the changed Python files, the initialization script syntax check, and `git diff --check` passed.

## Relational workflows, durable jobs, and S3

- Subagents implemented native identity, handovers, queued jobs, notifications, S3 storage and review files. Added native project and work services and review publication with frozen evidence.
- Verified the AWS credentials and configured bucket via read-only calls. Confirmed all four public access controls, versioning, and bucket-default AES256 encryption. The S3 adapter wrote, read, checked the checksum and deleted a transient object.
- Passed a native HTTP flow using PostgreSQL 16 and live S3, including private image and PDF files, work approval and evidence, and review publication/correction.
- Verified synthetic signed GitHub intake end to end with live S3, queue deduplication, worker import, and Admin conflict resolution. Deleted the exact S3 object versions used by the verification.
- Verified native-only Compose startup with an empty legacy state table and no exposed v1 routes.
- Verified upgrades through the dashboard revision, downgrade to compatibility, and re-upgrade on disposable PostgreSQL 16 with pgvector. Seven queue, notification and dashboard integration tests passed. The offline suite passed 93 tests, with environment-gated integration tests executed separately.
- Rebuilt after the final identity and conflict authorization changes, then booted the final image on a fresh PostgreSQL volume through revision 0009 with native-only mode and zero legacy state rows. Removed the disposable Docker verification stacks and volumes. The deployable image remains tagged acuityflow-backend:local.

## Frontend v2 and GitHub issue sync

- Added scoped project roster, handover, and GitHub connection discovery for the v2 UI.
- Native-only Docker startup and the HTTP work and review walkthrough passed. Both GitHub migrations upgraded, rolled back to the dashboard revision, and reapplied on a clean database.
- The Docker regression suite passed 93 existing tests. The new provider and browser tests are tracked separately.
- Replaced the browser's legacy workspace with the PostgreSQL v2 workflow. Local Vite and Vercel use same-origin v2 routing and native CSRF. Added role-aware setup, reviews, reporting, GitHub polling and ticket outbound controls. Frontend TypeScript and Vite production builds passed.
- Chromium completed same-origin v2 login, ticket creation with the native CSRF header, refresh, GitHub connection discovery, and sign-out. The production frontend build and five Node tests passed.
- Both GitHub suites passed together on disposable PostgreSQL with pgvector (12 tests) after granting the runtime logins CONNECT to the separate test database. The polling tests use the worker login, and the outbound fixture tests restricted API and worker access. GitHub HTTP and S3 responses were simulated.
- Rebuilt acuityflow-backend:local with the final source and migrations through 0011. The provided environment has GitHub OAuth app credentials; live sync needs a repository-scoped API token.

## Google Workspace mail

- Delegated SMTP configuration, account emails, and daily workflows to subagents. Coordinated a shared transactional email enqueue interface.
- Implemented Google Workspace SMTP with the app-password environment variable, native queued review and fallback notices, and daily and credential mail templates.
- Verified a fresh migration chain, runtime-role enqueue and delivery, and review notices on disposable PostgreSQL. Fixed the existing Alembic merge ID length that blocked the fresh migration.
- Targeted PostgreSQL suite passed all 19 tests. Frontend tests and the production build passed. Live Gmail delivery remains unverified.

## Automatic personal GitHub sync

- Traced native OAuth, App setup, and account page loading. Verified that GitHub Search requires separate issue and pull request queries for App user tokens.
- Added automatically loaded personal issue and pull request views with repository access checks and pagination.
- The targeted GitHub tests, frontend tests, build, and mocked Chromium checks for link and install redirects passed.
- Fixed import order flagged by Ruff. Its format check flags an existing callback line.
- The full backend suite had 138 passes and 14 skips. All nine date-sensitive failures reproduced against the unchanged checkout with the same local environment.

## GitHub work across authorized repositories

- Confirmed the account page needs repository-wide coverage in addition to personal results.
- Added automatic repository batches, per-resource errors, and links to the full repository lists.
- Passed 15 targeted backend tests, six frontend tests, Ruff lint and the frontend build.
- Chromium loaded both item types for five repositories across two batches after link and installation redirects and opened the selected repository’s full pull request list.
