# Implemented backend API contract

> **Current paths added since the table below:** `/auth/signup`, `/auth/verify-email`, `/auth/switch-organisation`, `/auth/password-reset/request`, `/auth/password-reset/complete`, `/invitations` and `/invitations/bulk`, `/work-calendars`, `/projects` create, `/dashboard`, `/tickets/{id}/comments`, `/tickets/{id}/assignees`, `/tickets/{id}/dependencies` (list/add/remove), `/leaves/{id}/cancel`, `/leaves/{id}/cancellation-decision`, sprint create/start/close/reopen/tickets/capacity/snapshots/burndown, `/sprints/{sprint_id}/tickets/{ticket_id}/remaining`, `/sprints/{sprint_id}/team-retro`, `/jobs/run-now`, `/jobs/run-due`, `/retention/run-now`, `/integrations/github`, `/integrations/{connection_id}/webhook`, `/checkins`, `/reports`, `/notifications`, `/evidence`, `/retrospectives`, `/retro-actions`, `/ai/messages`, `/ai/actions/proposals` (propose/list/confirm/dismiss), `/review-templates` (list/detail/create), `/review-cycles` (list/create/activate/exceptions/resolve/exports), `/reviews/{assignment_id}/reassign`, `/reviews/results/{result_id}/correct`, `/reviews/results/{result_id}/history`, `/review-forms/{form_id}/return`, `/review-forms`, `/exports`, `/attachments`, and `/audit`. See regenerated `docs/openapi.json` for exact methods and request schemas. The earlier table is a partial historical contract. Response schemas are still incomplete. Signup and password reset tokens are returned by the local demo adapter and never emailed.

Base URL: `/api/v1`. Authentication uses an `af_session` HttpOnly cookie. After login, write requests must send the `af_csrf` cookie value in `X-CSRF-Token`. CORS allows the exact configured frontend origin. HTTP errors return `{ "code": "HTTP_409", "message": "..." }` for explicit domain errors; FastAPI request validation uses its standard 422 detail structure.

| Method | Path | Current behavior |
| --- | --- | --- |
| GET | `/health`, `/ready` | Process and runtime readiness |
| POST | `/auth/login`, `/auth/logout` | Demo session creation/revocation |
| GET | `/auth/me`, `/me` | Current authenticated actor |
| GET | `/projects`, `/projects/{id}`, `/employees` | Scoped seed/runtime lists |
| GET | `/tickets`, `/tickets/{id}` | Scoped project ticket views |
| POST | `/tickets` | Create native manual ticket |
| PATCH | `/tickets/{id}` | Version checked manual edit, or pending simulated write |
| GET | `/sprints`, `/sprints/{id}/snapshots`, `/sprints/{id}/capacity` | Scoped seeded history and calculated capacity |
| GET, POST | `/leaves` | Scoped list and own request |
| POST | `/leaves/{id}/decision` | Manager/Admin decision, self approval denied |
| GET, POST | `/worklogs` | Scoped list and create |
| GET | `/integrations` | Visible simulated connections and capabilities |
| POST | `/integrations/{id}/sync` | Apply pending simulated writes or import issues from an opt-in read-only GitHub connection |

Manual ticket update returns a ticket view. Simulated ticket update returns `{status:"PENDING_SIMULATED_SYNC",commandId,ticket}` and does not alter the visible ticket until sync. Simulated sync returns `{mode:"SIMULATED",applied:[ids],conflicts:[ids]}`. Configured GitHub sync contacts the GitHub REST API and imports issues read only. See `docs/openapi.json` for generated request models and paths. Its response schemas are currently incomplete because response models are not yet declared on every route.

