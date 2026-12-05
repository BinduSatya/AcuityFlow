# Backend API contract

The running API publishes its OpenAPI contract at `/openapi.json`, with interactive docs at `/docs`. Operation paths use `/api/v1`. The [checked-in OpenAPI snapshot](openapi.json) can be refreshed from the backend directory with `python -m scripts.export_openapi`.

FastAPI generates request schemas. The contract layer in `backend/app/api_contract.py` and `backend/app/response_models.py` describes the success projections, error envelopes, security requirements and binary media types. Response schemas describe the existing wire fields, including mixed casing in older resources. Contract tests check schema references and selected HTTP responses.

## Authentication and errors

- Use the signed HttpOnly `af_session` cookie for authenticated reads. It carries user, membership, role and expiry claims; no server-side session row is created. For writes, send the `af_csrf` cookie and its matching value in the `X-CSRF-Token` header. Login has no session or CSRF prerequisite. Cross-origin browser requests use the configured frontend origin. See [browser authentication](authentication.md).
- Explicit application rejections use `{"code":"HTTP_409","message":"..."}` with the corresponding status code. Invalid request fields use FastAPI's standard 422 `detail` array. A request can also receive a domain 422 with the application envelope. Clients should handle both shapes.
- GitHub sends signed webhook requests with `X-Hub-Signature-256` and a stable `X-GitHub-Delivery` ID. Configure the `issues` event and preserve the exact body bytes when signing. This route uses provider authentication.
- Attachment upload and download use binary image media types. Review downloads use binary PDF, DOCX or XLSX responses. Session and access checks still apply to file retrieval.
- With Google Workspace mail enabled, signup verification and password reset send one-time credentials by email. Public responses set `demoToken` to null. Password reset returns the same response for known and unknown accounts. Local development without mail enabled returns development tokens. Admin invitation responses include a one-time token for private manual delivery.

## Workflows relevant to the handbook

| Operations | Behavior |
| --- | --- |
| `POST /tickets`, `PATCH /tickets/{ticket_id}` | Manual create records a ticket event and audit entry. Updates require the current version. A simulated update returns `PENDING_SIMULATED_SYNC` with the command and current ticket until explicit sync applies the change. Write-enabled GitHub operations return the canonical ticket after GitHub confirms the mutation. |
| `POST /integrations/github`, `PUT /integrations/{connection_id}/identities/{employee_id}` | Connect a known repository and verify a linked employee's GitHub account using account proof. Connections default to read-only. The [provider guide](provider-capabilities.md) explains `enable_writes`, the create `Idempotency-Key`, checked fields, permission checks and reconciliation after ambiguous responses. |
| `POST /integrations/{connection_id}/sync`, `POST /projects/{project_id}/sync` | Integration sync applies simulated commands or imports configured GitHub issues. Simulated command results include applied IDs and conflicts. Project sync is a separate simulated ticket refresh. |
| `POST /worklogs`, `PATCH /worklogs/{worklog_id}`, `GET /worklogs/{worklog_id}/history` | Log `WORK` or `PR` effort. An authorised edit supplies the active ID and version and creates a new ID pointing back through `supersedes_id`. History includes all revisions. List and effort calculations use active revisions. Closed sprint worklogs require amendment. |
| `POST /sprints/{sprint_id}/close`, `POST /sprints/{sprint_id}/reopen`, `GET /sprints/{sprint_id}/snapshots` | A manager closes a sprint at or after its project-local end date. Unfinished work requires a closure reason and becomes spillover. Completed, dropped and held work have separate outcomes. The final snapshot records capacity, scope and closure version. Reopening preserves earlier closure decisions. |
| `POST /jobs/run-now`, `GET /checkins`, `GET /reports` | Check-ins and reports run for a project-local date. Reports stored for the signed-in recipient show project-wide ticket facts for scoped managers and organisation Admins, or assigned work for a contributor on that project. Late check-in submissions can produce a new report revision. |
| `GET /sprints/{sprint_id}/team-retro`, `GET/POST /retro-actions`, `PATCH /retro-actions/{action_id}`, `GET /retro-actions/{action_id}/history` | Managers see shared submissions and team outcome counts. They assign submitted retros' actions to active project members. Owners and authorised managers can advance action status after closure. Status updates support optimistic versions and expose audit history to authorised callers. |
| `POST /review-forms/{form_id}/submit`, review result approval and publication, `POST /exports` | Required narrative fields must contain text. Required rating fields need a score and rationale. An independent Admin approves and publishes. Exports remain private and use the review access scope. |

See the [frontend route and API map](frontend-route-map.md) for browser entry points and the [product requirements](product-requirements.md) for acceptance scope.
