# Backend audit — 3 December 2026

> **Historical audit:** the initial decision table below predates later implementation and is not a current task/status list. Use [backend progress](backend-progress.md) for implementation status and [PRD traceability](product-requirements.md) for current requirements and gaps.

> **Current reconciliation:** This audit began before implementation and the table below records initial decisions. The live frontend now calls identity, dashboard, manual ticket assignment/comments, jobs, check-ins/reports, evidence/retrospectives, deterministic AI, review template/cycle creation, forms and private exports in addition to the original ticket/sync calls. `backend/tests/test_contract.py` checks those live paths against generated OpenAPI. The backend remains incomplete against the pasted prompt; see `docs/backend-progress.md` for current gaps. Existing frontend changes were preserved.

## Repository findings

The `backend/` directory was empty at the start of this task. The existing React frontend already had a typed domain model, local demo state, mock repository, live transport in `src/api/client.ts`, and a live-mode placeholder. There was no existing backend API, OpenAPI document, PostgreSQL schema, or migrations. Existing frontend edits were preserved.

The supplied seed contains 91 JSON collections under `metadata` and `tables`. It is synthetic; all active user password hashes are null. The seed is copied verbatim into `backend/data/seed/acuityflow.json`. Runtime changes are isolated in `backend/data/runtime/state.json`.

## Actual frontend network calls

Before this implementation, the only live network call was `GET /me` from `frontend/src/app/LiveUnavailable.tsx`. `frontend/src/api/client.ts` used `fetch` with credentials and did not add a CSRF header. Mock mode performed no HTTP calls. The existing feature pages used local demo state and were not wired to API endpoints.

The first live slice called `GET /me`, `POST /auth/login`, `POST /auth/logout`, `GET /projects`, `GET /tickets`, `POST /tickets`, `PATCH /tickets/{id}`, `GET /integrations`, and `POST /integrations/{id}/sync`. The client adds the CSRF token from the cookie on writes. Current calls from all live components are covered in `backend/tests/test_contract.py`; many older feature pages are not live-integrated.

## Contract and priority decisions

| Requirement | Priority | Decision | Gap |
| --- | --- | --- | --- |
| AF-001, AF-068 tenant and role scope | P0 | Create scoped session, project and ticket reads | Full cross-tenant test matrix and all resource scopes pending |
| AF-007, AF-008 identity | P0 | Demo login/logout, hashed runtime password, rate limit, local invite and organisation switch | Signup, email verification, bulk invite, reset pending |
| AF-011, AF-014 project work | P0 | Create project and ticket list plus basic live UI | Dashboard, filters, grouped views pending |
| AF-018, AF-019 tickets | P0 | Create/update/assign/comment manual tickets; queue simulated provider edits and reconcile on explicit sync | Provider create/comments, remaining effort pending |
| AF-021–AF-029 delivery | P0 | Seed snapshot reads; sprint start/close; leave/worklog writes and capacity recompute | Reopen/correction, daily snapshots and full charts pending |
| AF-030–AF-072 intelligence, reviews, exports | P0/P1 | Run-now jobs, deterministic chat, evidence/retro, seeded review forms/scoring/publication and private individual exports | Scheduler/channels, AI actions, review template/cycle creation, cycle exports, retention and production targets pending |
| AF-065–AF-067 providers | P0/P1 | Expose seed simulated data; pending outbox and explicit simulated ticket sync | Webhooks, pagination, conflict recovery and real provider adapter pending |

API paths follow `/api/v1`. Response fields for new live UI use camelCase; seed-shaped sprint snapshots and leaves still expose snake_case and require a proper DTO layer. OpenAPI is generated from the running FastAPI route schema; full frontend contract tests remain pending.

