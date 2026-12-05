# AcuityFlow product requirements and delivery scope

The confirmed product baseline is PRD v1.0 in section 01 of `AcuityFlow_Master_Handbook.docx` v1.1 (3 December 2026). Sections 02 and 09 narrow the first delivery to a hackathon demo. Section 03 describes the proposed PostgreSQL schema. Section 07 assigns RIS-01 through RIS-06 to Rishendra. The workbook structures inform the product data model and acceptance scenarios. Their sample records and cached totals are excluded from the demo fixtures.

Use this guide to trace requirements. See [backend progress](backend-progress.md), [frontend progress](frontend-progress.md), and the [provider capability matrix](provider-capabilities.md) for implementation status. The [API contract](api-contract.md) documents the available interfaces.

## PRD coverage

| Requirement IDs | Product behavior |
| --- | --- |
| AF-001–004 | Independent organisations, one workspace for manual and integrated work, evidence linked to reporting, and configurable review periods with human approval. |
| AF-005–010 | Effective dated project and sprint roles, independent reviewer scope, no self approval, verified identity and invitations, provider discovery, and employee identity mapping. |
| AF-011–016 | Project first navigation, capability based controls, fresh and scoped dashboards, ageing and spillover indicators, backlog, grouped sprint work, and ticket detail with source links. |
| AF-017–020 | Project setup with policy and role grants, native and provider ticket operations, allowed contributor edits, raw and canonical states, and explicit pending, conflict and retry states. |
| AF-021–026 | Sprint planning and manual closure, immutable baseline and closure versions, carryover, leave approval and cancellation, partial days, and capacity adjusted for approved leave. |
| AF-027–029 | Interactive burndown and delivery analytics from persisted daily snapshots, separately tracked scope changes, team and individual dimensions, and versioned late corrections. |
| AF-030–033 | Provider and manual check-in facts, missing context prompts, own draft and submission, manager correction requests, and version history. |
| AF-034–037 | Personal and team retrospectives with scoped reflections, evidence linked findings, and actions that can carry into later sprints. |
| AF-038–045 | Jobs due at 18:00 and 19:00 project local time by default, recipient scoped reports, notification preferences, delivery retry and fallback, and configurable evidence based escalations. |
| AF-046–049 | Scoped assistant grounded in deterministic facts and linked sources, explicit write confirmation with authorization and version rechecks, and retained action audit. |
| AF-050–053 | Searchable work history, evidence provenance and versions, manager attribution at occurrence, period and assignment scoped review evidence, and appropriate interpretation of leave and activity metrics. |
| AF-054–057 | Versioned templates with required and locked metrics, effective dated reviewer assignments, missing reviewer resolution, cycle dates and notifications. |
| AF-058–064 | Self and manager submissions, independent Admin approval and publication, optional cited drafting, explicit score normalization and consolidation, versioned corrections, scoped dashboards, and private PDF, DOCX and XLSX exports. |
| AF-065–067 | Provider adapters and capabilities, least privilege authentication, idempotent ingestion, incremental reconciliation, and version checked two way writes. GitHub is first. The next live connector is undecided. |
| AF-068–072 | Tenant isolation across every storage and execution path, private files and audit, retention policy, accessibility, operational measurements, and performance targets to validate. |

## Hackathon delivery

| Priority | What the playbook calls for |
| --- | --- |
| P0 | One seeded, tenant ready organisation with Admin, Manager and Contributor access. GitHub import and a manual project, project/sprint/ticket navigation, and one authorised ticket write. Use a labelled fixture if live GitHub access is blocked. |
| P0 | Leave approval changes capacity, worklogs can be edited, and sprint snapshots support an interactive ticket burndown. A simple work calendar and capacity policy suffice for the demo. |
| P0 | Run check-ins and reports on demand, show in-app delivery and email preview, and link risk or report facts to evidence. One deterministic rule set suffices. |
| P0 | Individual and team retrospectives, one seeded review template, per-manager review with a two-reviewer fixture, independent Admin approval, and a published human score. |
| P1 | GitHub webhook, one live chat channel, multi-manager weights, template builder and exports. Prioritise one adapter and one export format. Dependency paths, action preview and evidence timelines are optional enhancements after P0. |
| P2 | Jira or Azure DevOps live sync, public tenant provisioning, all notification channels, advanced graph features, HRMS and enterprise SSO. The full PRD remains the product baseline. |

The playbook targets React, FastAPI, PostgreSQL and one worker, with a repeatable Compose environment. The checked-in backend currently uses a single writer JSON store. See the [migration plan](migration-plan.md) for the PostgreSQL handoff. Describe fixture, simulation and live provider behavior explicitly during the demo. Use synthetic employees, a safe sandbox repository and a seeded offline fallback.

## Workbook fields and domain rules

| Workbook and range | Mapping and acceptance rules |
| --- | --- |
| `Burn Down and Retro.xlsx`, `MS 222 Burn Down` rows 1–9 | Release and working days, holidays, planning/release/PR/training/other overhead, bandwidth, and planned/unplanned leave feed capacity. Store minutes, use configured daily hours, and round for display. Approved leave adjusts availability across projects. Show pending impact separately and prevent double deductions and allocations above capacity. Track available versus allocated estimate and estimated versus burned work. |
| `MS 222 Burn Down` row 9 headers and rows 10–201 ticket grid | Map configurable category, source identifier, canonical/raw status, owner, estimate and worklog allocations. A shared ticket counts once, with separate employee records for effort. Keep PR effort, reviewer, rounds, comments, changed files, added/deleted lines and commits as source linked data. Record reopens, linked bugs and environments, spillover with reason, escalation and training flags, and demo feedback with provenance. Preserve missing or `NA` values as unknown or inapplicable. |
| `Burn Down and Retro.xlsx`, `Copy of MS 225 Retro` columns A–K | Capture successes, challenges, unclosed tickets, platform and prior sprint bugs, improvement ideas and assigned actions. The PRD adds learning and next sprint goals, visibility rules, action due dates and history. Derive total, closed, spillover, dropped/hold, effort, closure rate and missing reasons from stored facts. The workbook references an absent `MS 225 Burn Down` tab, so its linked or cached totals cannot verify these facts. |
| `Monthly Review.xlsx`, `Sheet1` | Use configurable monthly fields for delivery and complexity, peer reviews, quality, learning and ideas, demos and support, goals, employee reflection and lead feedback. Separate employee statements, verified evidence and reviewer feedback. Keep blank values and `NA` distinct from zero. |
| `Semi Annual Review.xlsx`, `2026` | Use configurable weighted criteria, a declared scale and rating bands, separate self and reviewer ratings/comments, goals, sign-offs and publication. Apply explicit missing-score and consolidation policies. Approved leave provides availability context and carries no performance penalty. Raw hours and activity counts cannot independently lower a score. |

Recompute formula results from canonical records. The burndown workbook uses fixed ranges, per-person columns and Google Sheets-specific formula wrappers. Actual remaining effort comes from stored remaining estimates or unfinished ticket counts at each cutoff. Logged hours do not by themselves decrease remaining effort. Historical views use stored snapshots and source events. The appraisal workbooks inform template design and contain personal material that must stay out of documentation examples, fixtures and AI context.

## Rishendra's delivery checklist

The status below records implementation and tests available on the branch. Each gate also needs shared environment acceptance evidence.

| Gate | Branch status and evidence | Remaining acceptance and blockers |
| --- | --- | --- |
| RIS-01 / L0 | OpenAPI has typed success projections, domain errors, session/CSRF and webhook security schemes, and binary upload/download media types. Tests check schemas and selected response shapes. [API contract](api-contract.md), [contract tests](../backend/tests/test_openapi_contract.py). | Confirm contracts with Amarnadh and Mohan. Rahul and Karthik supply the shared Compose, schema and fixtures needed to demonstrate the full L0 gate. |
| RIS-02 / L1 | Local auth, seeded accounts and invitations, project grants, project/ticket API, known repository connection, GitHub import and signed webhook handling. [Identity demo tests](../backend/tests/test_demo_accounts.py), [provider read tests](../backend/tests/test_github_service.py). | Demonstrate scoped login and manual/GitHub views together. Rahul supplies the sandbox credential and repository, Karthik supplies durable tenant fixtures, and Amarnadh owns provider onboarding in the UI. |
| RIS-03 / L2 | Manual creates and updates retain events and audit. Opt-in GitHub issue creates and updates check project and provider rights, and include retry or conflict handling. Worklog edits preserve revisions. Closures snapshot capacity, scope and distinct completion, dropped, hold and spillover outcomes. [GitHub write tests](../backend/tests/test_github_writes.py), [worklog tests](../backend/tests/test_worklog_versions.py), [closure tests](../backend/tests/test_sprint_closure_outcomes.py). | Demonstrate a sandbox write with Rahul's credentials and a verified employee link. Demonstrate ticket update to interactive burndown and leave to capacity with Amarnadh. Karthik owns implementing the durable schema. |
| RIS-04 / L3 | Local check-in/report jobs and scheduler, project-role report scope, scoped deterministic assistant and confirmed manual actions, scoped team retro metrics and action lifecycle with history. [Report tests](../backend/tests/test_jobs.py), [retro tests](../backend/tests/test_team_retro.py), [assistant action tests](../backend/tests/test_ai_actions.py). | Demonstrate run-now delivery with the shared worker and email preview from Rahul, and source-linked AI reports with Mohan. Bedrock access and shared evidence integration are unverified here. |
| RIS-05 / L4 | Native PostgreSQL reviews provide versioned typed templates and monthly/semiannual presets, historical multi-manager assignments, stage deadlines and drafts, missing-reviewer recovery, audited reassignment/waiver and corrective returns, scoped evidence and goals, cited human-reviewed suggestions, selectable Admin or weighted manager scoring with missing-score policy and rating bands, exact-version publication and acknowledgment, and private individual/cycle PDF, DOCX and XLSX exports. [Lifecycle tests](../backend/tests/test_native_review_workflow.py), [rubric tests](../backend/tests/test_native_review_rubric.py), [native HTTP tests](../backend/tests/test_native_http.py). | Confirm the scoring policy with product owners and exercise the seeded multi-reviewer demo, private exports, and configured mail/chat delivery on the shared stack. |
| RIS-06 / L5 | Local tests exercise webhook replay, sync conflict, tenant and project boundaries, historical records and seed reset. An API end-to-end path covers ticket, sprint, worklog, check-in/report, retro, two-reviewer publication and private export across a runtime restart. Provider tests use a controlled HTTP transport. [P0 handoff test](../backend/tests/test_delivery_to_review.py), [provider replay tests](../backend/tests/test_github_service.py), [tenant tests](../backend/tests/test_tenant_isolation.py), [reset tests](../backend/tests/test_reset_demo.py). | Record shared-stack results, verify live provider semantics, and rehearse Compose reset and offline fallback with Rahul. Database isolation needs Karthik's two-tenant fixture and migrations. |

Use PRD QA-01–QA-10 and handbook section 09 as acceptance references. The complete PRD QA set includes cross-tenant identity, mixed project grants, backlog and unassigned work, shared-ticket counts and leave, closure history, notification timing and deduplication, retro actions, multi-manager reviews, provider failure and replay, and scoped evidence and confirmed actions. The delivery checklist also calls for typed API responses and errors, authorisation and tests, migration/seed notes, and verifying the integration gate with a teammate.

## Branch verification

On 5 December 2026, the full backend suite passed **178 tests with 18 environment-gated skips** under the fixed demo clock. Focused export and rubric suites passed 10 tests after the final PDF and scoring updates. Frontend tests passed 6 and the production build passed; Ruff and `git diff --check` passed for changed Python files. Native migration, browser and private export workflows ran on disposable local PostgreSQL. Docker image build and shared Compose, live GitHub, database migration and external-service acceptance still require their deployment environment and owners.
