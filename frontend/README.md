# AcuityFlow frontend

A production-minded React starter for AcuityFlow: an AI-assisted engineering operations platform. Sprint Intelligence is the core module; Performance Reviews is an optional governed add-on that consumes approved, versioned sprint evidence.

## Start in Cursor

1. Unzip this folder and open `acuityflow-frontend` in Cursor.
2. Open the terminal and run:

   ```bash
   npm install
   cp .env.example .env
   npm run dev
   ```

3. Open `http://localhost:5173`.

The starter uses mock data so every page works before the backend exists. Replace imports from `src/data/mock.ts` with TanStack Query hooks that call `src/api/client.ts`.

## Technology choices

- React 19 + TypeScript + Vite
- Material UI 7 for accessible components, theming and responsive behavior
- React Router for module routes
- TanStack Query for API cache, retries and mutations
- REST for commands/queries; SSE or WebSocket only for live sync jobs and chat tokens
- Feature flags for optional modules such as Performance Reviews and Azure DevOps

## Product navigation and page plan

| Route | Page | What it should show | Primary buttons and behavior |
| --- | --- | --- | --- |
| `/` | Executive overview | Sprint health, delivery confidence, open risks, team focus, trajectory, capacity and risks with evidence | **Sync now** starts a sync job and streams status; **Create report** opens report composer; **Review** opens a risk evidence drawer; **View all risks** applies risk filters |
| `/sprint` | Sprint cockpit | Sprint goal, dates, completion, delivery state and Kanban-style normalized work | **Configure sprint** edits goal, project mapping and thresholds; **Send stand-up brief** previews recipients/content before sending; selecting a card opens work-item detail |
| `/work-items` | Work items | Searchable, filterable table across Jira/Azure DevOps with status, owner, points and last update | **Filters** opens saved filters; **Export** creates a permission-filtered CSV/XLSX; **Open in Jira** opens selected source records; row click opens evidence/history drawer |
| `/people` | People & capacity | Capacity, assigned load, completed work and support signals; no automatic performance rating | **Manage team** edits membership/capacity; **View evidence** opens source-linked delivery evidence; team/person filters must respect manager scope |
| `/reports` | Reports & summaries | Daily briefs, sprint risk digests, end-of-sprint summaries and delivery history | **New report** opens schedule wizard; **Edit** changes recipients/rules; **Generate** freezes a cutoff snapshot and creates a downloadable report |
| `/assistant` | Ask Acuity | Permission-aware Q&A with citations, timestamps, feedback and relevant follow-ups | **Ask** sends query; suggestion chips populate the composer; citation buttons open source evidence; thumbs up/down captures evaluation feedback |
| `/reviews` | Performance reviews | Monthly/half-yearly cycles, stages, deadlines, completion and immutable evidence snapshots | **Create review cycle** selects a versioned template; **View evidence** shows approved snapshot; **Open cycle** loads role-specific form; later add submit, finalize, lock and authorized reopen actions |
| `/integrations` | Integrations | Jira, Azure DevOps, HRIS, Teams, Slack and email connections with health and last sync | **Add integration** opens provider catalog; **Connect** runs OAuth/config wizard; **Manage connection** shows scopes, webhooks, sync cursors, logs and disconnect confirmation |
| `/admin` | Administration | Organisation, RBAC, SSO, signal rules, calendars, notification policies, review governance, audit, cost and retention | Each row opens its configuration page/drawer; the AI disclaimer switch controls global evidence/confidence display policy |

## Essential detail views and dialogs to implement next

1. **Work-item drawer** — current fields, provider link, change timeline, comments, AI summary, risks and cited evidence.
2. **Risk evidence drawer** — detected rule/model, confidence, contributing facts, history, acknowledge, assign, dismiss-with-reason and false-positive feedback.
3. **Stand-up composer** — audience, channel, preview, factual cutoff, cited changes, send now and schedule.
4. **Integration wizard** — provider selection, OAuth, scope verification, project mapping, first sync and health check.
5. **Report builder** — report type, projects, recipients, schedule, timezone, working calendar, fallback channel and preview.
6. **Review workspace** — employee evidence, self-review, independent reviewer feedback, rating scale, submit confirmation, audit timeline and lock/reopen controls.
7. **Notification centre** — sync failures, action-required risks, review deadlines and report delivery failures.

## Visual direction

- Calm engineering-operations UI: dark navy navigation, cool neutral canvas, violet intelligence accent and teal success accent.
- Dense enough for managers, with generous spacing around decisions and risk evidence.
- Desktop uses a permanent sidebar; tablet/mobile uses a drawer.
- Status is never communicated by color alone: every state has text.
- AI insights always display source count, citations, timestamps, confidence when available and a decision-support disclaimer.
- Confidential review content must never appear in general sprint search, notifications or the assistant without the separate review permission scope.

## Roles and visible capabilities

| Role | Default access |
| --- | --- |
| Employee | Own work, sprint context, own review tasks and approved evidence |
| Team lead | Scoped team/sprint dashboards, reports, risk handling and assigned reviews |
| Project manager | Project-wide sprint intelligence, configuration and reporting |
| HR reviewer | Review templates/cycles, authorized evidence, finalization and audit actions |
| Management | Aggregated cross-project views; no private comments unless explicitly allowed |
| System admin | Tenant, integration, RBAC, retention and operational configuration |

Hide unauthorized actions in the UI, but always enforce permissions again in the API. Treat roles as permission bundles, not hard-coded page checks.

## Suggested source structure after the first backend integration

```text
src/
  api/                 # fetch client, generated types, query keys
  app/                 # providers, route guards, feature flags
  components/          # reusable design-system components
  features/
    sprint/            # routes, queries, drawers, forms
    work-items/
    people/
    reports/
    assistant/
    reviews/
    integrations/
    admin/
  layout/
  pages/               # current prototype routes; migrate into features
  data/                # mock fixtures only
```

## Backend endpoints the frontend expects

Use tenant and permission scope from the authenticated session, never from a client-provided tenant ID alone.

```text
GET    /me
GET    /projects
GET    /projects/{projectId}/active-sprint
POST   /projects/{projectId}/sync
GET    /sprints/{sprintId}/overview
GET    /sprints/{sprintId}/work-items
GET    /work-items/{workItemId}
GET    /sprints/{sprintId}/risks
PATCH  /risks/{riskId}
GET    /teams/{teamId}/capacity
GET    /reports
POST   /reports
POST   /reports/{reportId}/runs
POST   /assistant/queries
GET    /assistant/queries/{queryId}/events     # SSE
POST   /assistant/answers/{answerId}/feedback
GET    /integrations
POST   /integrations/{provider}/authorize
POST   /integrations/{provider}/test
GET    /review-cycles
POST   /review-cycles
GET    /review-cycles/{cycleId}
POST   /review-assignments/{id}/submit
POST   /review-cycles/{cycleId}/finalize
POST   /review-cycles/{cycleId}/reopen
GET    /audit-events
```

For long-running commands, return `202 Accepted` with `{ job_id, status_url }`. The UI should display queued/running/completed/failed states and allow safe retry. Include `correlation_id` in API errors.

## Recommended implementation order

### Phase 1 — Shell and contracts

- Finalize tokens, responsive shell, authentication, `/me`, route permissions, error boundary and API error format.
- Introduce MSW or a mock adapter so frontend and backend can work independently.
- Define OpenAPI-generated TypeScript types and query-key conventions.

### Phase 2 — Sprint Intelligence MVP

- Connect overview, sprint cockpit, work-item table/detail and evidence drawer.
- Add sync job status, stale update rules, risk feedback and optimistic-safe mutations.
- Complete loading, empty, partial, error and access-denied states for every page.

### Phase 3 — Reports, reminders and assistant

- Build report/notification wizards, delivery history and preview.
- Add streaming assistant answers, citations, retrieval trace metadata and feedback.
- Add global search and notification centre.

### Phase 4 — Integrations and administration

- Provider OAuth/configuration flows, project mapping, health, webhook/sync diagnostics.
- RBAC editor, calendars, signal thresholds, notification policies, audit and AI usage.

### Phase 5 — Performance Reviews

- Enable behind a feature flag after review permissions and evidence contracts are stable.
- Implement versioned templates, role-specific cycle workspace, independent reviewers, submission confirmation, locking, authorized reopening and audit history.

## Definition of done for each page

- Desktop, tablet and 360px mobile layouts verified.
- Loading, empty, partial data, API error, stale data and unauthorized states implemented.
- Keyboard navigation, visible focus, labels and contrast checked.
- Analytics events defined for primary actions without sending confidential content.
- Unit tests for transformations and permissions; component tests for critical actions; Playwright happy path.
- No cross-tenant data in cache keys, logs, exports or error messages.
- AI content shows evidence and cannot silently trigger a rating, notification or workflow transition.

## Cursor kickoff prompt

Paste this into Cursor after opening the project:

> Continue the AcuityFlow frontend using the README as the product contract. Preserve the current visual system and responsive AppShell. First create a typed mock service layer and TanStack Query hooks for the overview and sprint routes. Add loading, empty, error and permission-denied states. Keep all backend calls in `src/api`, use feature-based folders, and do not hard-code tenant IDs or role checks in components. Run `npm run build` after each logical change.
