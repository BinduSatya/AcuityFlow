# Findings

Project documentation and branch findings will be recorded here.

## Documentation baseline
- `docs/backend-progress.md` and `docs/frontend-progress.md`, dated 4 Dec 2026, are the current status documents.
- The backend is a single-writer JSON-backed prototype; frontend is live API only.
- Documented implemented flows include identity, project/ticket/sprint, leave/worklog, check-ins/reports, deterministic assistant, reviews, evidence/retros, exports/attachments, retention cleanup, and opt-in read-only GitHub issues/webhooks.
- Explicit broad gaps include real email, full tenant/resource coverage, full frontend feature integration, provider write/OAuth/PR flows, scheduled external channels, analytics, scalable persistence/scheduling/exports, comprehensive retention, production hardening.
- The docs themselves disagree about frontend URL/routes (route map says hash routes; README describes one root SPA panel) and verification claims need latest run evidence.

## Branch audit
- Local branch: `main` at `f5e0d52`, equal to `origin/main` and `origin/HEAD`. No other local branches.
- Remote-tracking refs: `origin/BSA-RBAC` (`5c59ee0`), `origin/MOHAN-ticket_sync` (`84c276b`), `origin/feat/contributor-work-ownership` (`116233c`), `origin/feature/data-layer` (`c01851a`). Every tip is an ancestor of `main`; each has zero commits unique to it. No branch-only work is pending in these refs.
- The visible branch work includes GitHub issue import/webhook ingestion, evidence-linked reviews/work history, and simulated project ticket refresh; these are integrated into main. `feature/data-layer` is an older merge point.
- This audit uses refs already in the clone; no remote fetch was performed.

## Completed in the current prototype
- Live-only React frontend using backend API; eight-account demo topology with admin, two project managers, and five cross-project contributors.
- Local JSON backend with role/project scoping; identity flows, manual project/ticket actions, sprint/capacity/leave/worklog, jobs/check-ins/reports, deterministic assistant actions, evidence/retros, review lifecycle, exports/attachments, cleanup, and opt-in read-only GitHub issue import plus signed webhooks are documented as implemented.
- This is completion of prototype slices only. The current progress docs mark every broad AF group partial, not fully done.

## Earlier docs-only backlog
The initial repository-doc-only backlog has been superseded by the source-driven Rishendra backlog below, which incorporates the handbook and spreadsheets.

## Scope cautions
- `docs/backend-progress.md` is the newest implementation summary (4 Dec 2026); the audit and API contract pages contain historical text and must not be treated as current status alone.
- No tests were run for this inventory. The clone was not fetched, so this branch check covers locally available refs.

## Source documents read: initial PRD sections
- The actual source is `AcuityFlow_Master_Handbook.docx` (master handbook version 1.1, with confirmed PRD version 1.0) plus three workbooks: `Burn Down and Retro.xlsx`, `Monthly Review.xlsx`, and `Semi Annual Review.xlsx`.
- The handbook explicitly says the confirmed PRD is the full baseline; the hackathon playbook narrows the initial build to one tenant-ready environment, GitHub and manual projects; deferred requirements are not cancelled.
- PRD §§01–09 cover multi-tenant product, strict role/reviewer boundaries, identity/invitations, UI, dashboard/discovery, project/ticket operations with two-way provider sync, sprint lifecycle, capacity/leave, and mapping Excel fields. Notable requirements include all three user roles, tenant-isolated Admin, reviewer independent from manager, cross-provider identity dedup, contributor-authorized ticket creation, provider writes, immutable closure snapshots, and dynamic capacity calculations.
- This adds a key task: reconcile current prototype against explicit PRD and workbook criteria; earlier repo-doc-only backlog omitted requirements that the PRD details.

## Source documents read: full PRD and execution plan
- Read the complete handbook through AF-072 and QA-01–QA-10. It confirms scope tiers: P0 MVP is one org with tenant-ready RBAC, GitHub + manual project, ticket/sprint/capacity/leave, actual snapshots and burndown, run-now check-in/report with in-app/email preview, evidence-linked AI, retro, and human-approved review; P1 includes live chat channels, multi-manager weights, template builder, export, webhook; P2 includes Jira/ADO, full tenant provisioning and enterprise features.
- Important release criteria are explicit: compose+seed+OpenAPI, login+ticket view, ticket update impacts burndown / leave impacts capacity, check-in/report + AI+retro, self-review→manager→Admin publish, then clean reset and offline fallback. Each endpoint needs typed request/response, authorization, errors, migration/seed support and tests.
- The handbook's logical schema is proposed, not executed; its hackathon decision is React/FastAPI/PostgreSQL, one seeded tenant but tenant-ready from first migration, GitHub+manual, one worker, source-linked AI. Current repo docs say JSON single-writer and no migration, so this is a concrete gap.
- Rishendra-owned RIS checklist is still the best task framing: RIS-01 contracts; RIS-02 auth/RBAC/GitHub read/project/tickets; RIS-03 provider-checked ticket writes/sprint/leave/worklog with events; RIS-04 retro/closure/scoped AI + worker integration; RIS-05 review APIs/exports and self-approval prevention; RIS-06 webhook replay/conflict/tenant/permissions/E2E. Current implementation covers many local slices, but provider writes, durable DB/worker, complete tenant isolation and end-to-end acceptance remain open.
- Key cross-team blockers named in the handbook: Karthik is sole migration integrator; Rahul owns Compose/secrets/credentials/worker/deployment; Amarnadh owns UI contracts/fixtures; Mohan owns AI/automation/review contracts. Provider API scopes, AWS Bedrock access and SES status must be verified. Also unresolved: second-provider order, retention/RPO/RTO, notification thresholds, review scoring defaults, conflict policy, leave approver.
- Keep P0 demo scope separate from deferred full PRD: user-specified precedence says deferred features are not cancelled.

## Excel workbook requirements
- `Burn Down and Retro.xlsx` contains the sprint capacity/ticket grid and retro questionnaire. Capacity inputs include working days, holidays, overhead buckets, bandwidth, planned/unplanned leave, estimates, per-person burned hours and available hours. Ticket dimensions include category/status/owner/provider ID, estimates, PR hours/reviewer/iterations/comments, completed/reopened/bugs, spillover/reason, escalation/training flags, code-change counts and demo feedback. Product work should normalize this dynamically; do not hard-code spreadsheet columns or treat unknown/NA as zero.
- Its retro template covers what went well, challenges, unclosed tickets, platform bugs, prior-sprint bugs, improvement ideas, action items, owner and status. The workbook references an absent `MS 225 Burn Down` sheet and includes Google Sheets-specific formulas; handbook says not to infer historical charts from cached values.
- `Monthly Review.xlsx` and `Semi Annual Review.xlsx` contain example review dimensions. Monthly includes delivery/complexity, peer review/bugs, learning/ideas, support/demos, goals and lead feedback. Semiannual has weighted role-specific KRAs, employee and multiple reviewer ratings/comments, goals, sign-offs, weighted score and rating bands. These are confidential employee appraisal data; the PRD says review categories should be configurable and not treated as exact company-wide fields.
- For product implementation, derive the common review system from configurable templates/cycles and scoped evidence; do not copy example employee scores/comments into fixtures or AI prompts.

## Rishendra's actionable backlog (reconciled to code status docs + handbook)

### P0: finish/verify the demo path
1. **RIS-01 — Freeze backend/API contracts with the team.** Current endpoints exist, but response schemas are incomplete and DTO naming is inconsistent. Publish typed request/response/error schemas for auth, tickets, sprints, delivery, AI, reviews and exports; align with Amarnadh's UI contract and Mohan's AI/review services. **Blocker:** UI and AI/review contract owners must agree on shared shapes.
2. **RIS-02 — Make auth/RBAC complete across resources.** Login/signup/invitation/reset/org-switch and core role/project scope exist. Finish server-side tenant/resource/action/provider authorization for every API, worker and export; keep Admin org-scoped, support distinct manager/contributor grants, deny self-approval, test cross-tenant ID manipulation. **Blocker:** Karthik owns DB migrations; current JSON store cannot prove DB-level tenant-safe FKs/RLS.
3. **RIS-03 — Close ticket/delivery vertical slice.** Manual ticket create/update, comments/assignment/dependencies, sprint/leave/worklog APIs and local snapshots exist. Verify write→event/audit→burndown, leave→capacity, immutable closed history, idempotency/conflict behavior; fill missing estimate/PR/worklog and historical actor/scope mappings needed by the workbook. **Blocker:** provider permissions/API credentials for real GitHub writes; some data (PR/code metrics) requires GitHub App scopes and provider mapping.
4. **RIS-04 — Complete job/retro/scoped AI integration.** Local jobs, retrospectives, and deterministic assistant/action proposals exist. Complete the demo chain: run-now check-in/report, evidence-linked facts, scoped action confirmation/audit, close-sprint/retro handoff, notification preview/failure state. **Blocker:** Rahul's worker/runtime integration and Mohan's AI/report contracts; Bedrock access is unverified.
5. **RIS-05 — Verify review API lifecycle against PRD.** Template/cycle creation, assignments, forms, scoring, approval/publication, corrections and exports are implemented locally. Validate multi-manager historical scope, configured consolidation weights, locked metrics, required fields, private employee results, and async/export access rules; confirm no self-scoring/approval. **Blocker:** review scoring defaults and Mohan's shared review contract; Karthik schema for durable versions.
6. **RIS-06 — Execute acceptance tests and fix failures.** Add/run the full QA-01–QA-10 cases: tenant/project boundaries, replay/idempotency, sync conflicts, frozen snapshots, leave/capacity, duplicate notification prevention, review flow/export, prompt injection and clean reset/offline fallback. Test files exist, but this audit did not execute them and docs say tenant/resource coverage is incomplete. **Blockers:** Rahul's shared Compose/provider test environment and Karthik's two-tenant DB fixture.

### P1: full product requirements (beyond demo cuts)
- Implement true GitHub two-way ticket sync, provider write/create, PR/commit/review/event import, OAuth/App lifecycle, incremental polling, retry/rate-limit and tombstone reconciliation; today GitHub is documented as read-only issues/webhook and simulated writes remain local.
- Replace local JSON runtime with PostgreSQL/Alembic schema, tenant-safe foreign keys/RLS, append-only audit/events, durable outbox/job runs and private object storage. **Blockers:** Karthik is sole migration integrator; complete all seed/reference validation and obtain backup/rollback decisions.
- Add real email and one live external channel with verified recipient preferences/fallback; current demo tokens are shown locally and no email is sent. **Blockers:** Rahul verifies SES/Mailpit/runtime, channel credentials and product policy.
- Complete PRD dashboard, interactive charts and ticket detail/history with unknown-vs-zero semantics, per-person allocations, PR/bug data and historical manager attribution. **Dependency:** Amarnadh owns UI; Rishendra supplies typed APIs and data.
- Define unresolved policies: second provider (Jira vs Azure DevOps), conflict resolution, leave approver fallback, notification thresholds, review weights/scales, retention, RPO/RTO and performance targets.

### Workbooks and data caveats
- Do not import hard-coded names or fixed workbook columns. Build dynamic categories, people allocations, capacity and configurable review metrics.
- `Burn Down and Retro.xlsx` references a missing `MS 225 Burn Down` tab and contains Google Sheets-specific formulas. The handbook says to recompute from source events and not infer history from cached formula values.
- `Monthly Review.xlsx` and `Semi Annual Review.xlsx` contain personal appraisal material; only their configurable field structures should inform fixtures/templates.

## New branch completion and verification
- Branch: `rishendra/complete-prd-work`.
- Branch implementation now adds complete OpenAPI success/security/error/file projections, GitHub issue writes with account proof and idempotent reconciliation, manual ticket create audit/event records, editable versioned worklogs, closure outcome snapshots, project-role report scoping, review narrative validation, and retrospective action lifecycle/history.
- Updated `docs/product-requirements.md`, `docs/api-contract.md`, `docs/backend-progress.md`, `docs/provider-capabilities.md`, and `docs/frontend-route-map.md` with actual branch behavior and remaining work.
- Backend verification: 90 tests passed, including the P0 handoff through private export; Ruff lint passed; changed Python files are formatted; `git diff --check` passed. Repository-wide format check still reports an unchanged baseline issue in `backend/tests/test_core.py`.
- Items still blocked or requiring shared acceptance: live GitHub sandbox and account proof; Karthik's PostgreSQL migrations and two-tenant fixture; Rahul's Compose worker and email preview; Amarnadh's frontend workflows/charts; Mohan's Bedrock and shared review/AI contract. These are outside the local branch implementation and are listed against RIS-01–RIS-06 in the PRD trace.

### Source links and interpretation
- Handbook: `AcuityFlow_Master_Handbook.docx`, especially PRD AF-001–072, execution playbook, and Rishendra checklist RIS-01–RIS-06.
- Workbooks: `Burn Down and Retro.xlsx`, `Monthly Review.xlsx`, `Semi Annual Review.xlsx`.
- Implemented-state claims are reconciled against `docs/backend-progress.md`, `docs/frontend-progress.md`, `backend/README.md`, and `docs/provider-capabilities.md`; the source handbook's empty checkboxes are not treated as current status.

## PostgreSQL deployment review

- The handover specifies a fresh PostgreSQL 16 deployment with pgvector, six business schemas, 40 tables, and one Alembic baseline.
- FastAPI services currently read and mutate shared dictionaries through the store interface. The fixture uses legacy IDs and a distinct multi-tenant model.
- The DDL is embedded in the text file and requires reordering table creation ahead of circular foreign keys and RBAC helpers ahead of the responsibility trigger.
- Compose will use separate migration/API/worker roles and an extra schema for the existing demo persistence interface.

## Remaining deployment integration

- AWS credential and S3 configuration keys are present in backend/.env. Values are excluded from notes and command output.
- The existing API's legacy identifiers and tenant model differ from the relational schema. Native endpoints will use a separate version while existing demo clients retain their contract.
- The configured S3 bucket has all four public-access controls enabled, versioning enabled, and AES256 default encryption. The verification did not change its settings.
- Native GitHub issue intake accepts signed webhooks and archives originals. Native outbound and polling, secondary provider parity, frontend v2 cutover, and Bedrock-backed retrieval are still separate release work.

## Frontend v2 and GitHub sync

- Native UI needs project member, handover, and GitHub connection discovery endpoints.
- GitHub issue polling shares the verified webhook's normalization and conflict handling. Provider polling and outbound writes require per-repository opt-in.
- The outbound queue uses an explicit user action after saving a native issue. The worker rechecks the user's current scope before sending provider changes.

## Google Workspace mail

- The handbook requires account verification, invitations, reset, check-ins, recipient-scoped reports with separate incomplete-ticket reminders, and review cycle notices. Google Workspace SMTP replaces SES for this implementation.
- Native scheduled work uses PostgreSQL leases and deduplicated job keys. Reuse this queue for notification email.

## Automatic personal GitHub sync

- Native OAuth and App setup redirects both land on the GitHub account page.
- Personal GitHub access uses each user's App token. Project issue polling uses separate credentials and requires an explicit project mapping.

## GitHub work across authorized repositories

- Global Search only returned authored or assigned items and applied a shared result cap. The repository browser fetched one repository and resource type at a time.
- GitHub App user tokens can list issues and PRs directly in authorized repositories, including work authored by teammates.
