# AcuityFlow frontend — local demo

This React 19, TypeScript, Vite, Material UI, React Router, and TanStack Query frontend is an interactive **local simulation** of Northstar Digital's engineering operations workspace. It does not connect to Jira, Azure DevOps, GitHub, chat, or email. Ticket and pull request facts are fixture data; local actions change AcuityFlow projection state only.

## Run and build

```bash
npm install
npm run dev
npm test
npm run build
```

Open `http://localhost:5173`. The source ZIP excludes `node_modules` and `dist`; install dependencies after extraction. The demo clock starts at **2 December 2026, 10:00 Asia/Kolkata**. Reset demo restores all fixtures and local actions.

## Current page map

| Route | Functional local flows |
| --- | --- |
| `/` | Project switcher, computed sprint totals, source-linked risks and GitHub activity, demo clock advance |
| `/projects`, `/projects/:projectId` | Project directory, workspace tabs, create/map configuration, sprint goal, milestone, membership and capacity |
| `/sprint` | Sprint board, source ticket details, stand-up preview, monitoring configuration link |
| `/work-items` | Project-scoped search, status/assignee/risk filters, board/table switch, source and PR detail drawer |
| `/people` | Membership, capacity, assigned effort and blockers without employee scoring |
| `/reports` | Composer, scope/recipients/schedule/channels, preview and local generated runs |
| `/assistant` | Local response flow with exact facts, interpretation, ticket citations and feedback |
| `/reviews` | Role-specific self-review, independent reviewer feedback, HR finalization/reopen, October report and approved frozen evidence |
| `/integrations` | Connection detail and deterministic GitHub event simulator with deduplication and retry |
| `/admin` | Organization, rules, policies, audit, review metrics and versioned template draft/publish |
| `/notifications` | Inbox, policy preview, delivery log, Teams failure and email fallback simulation |
| `/settings/preferences` | Channel preference, timezone and quiet hours |

## Demo roles

The top bar role switcher provides Amarnadh (Project Manager), Maya (Employee), Nisha (Team Lead), Kavya (HR Admin), and Ravi (System Admin). Amarnadh manages project monitoring and reports but cannot read confidential reviews. Maya can write her own self-review; Nisha can provide assigned reviewer feedback; Kavya governs reviews and templates; Ravi sees organization and integration settings without review content. These are **frontend demo gates**; the later API must enforce authorization separately and must derive tenant and review scope from the authenticated session.

## Acceptance walkthrough

1. Open Overview on AcuityFlow Platform. Sprint 24 shows **6 items, 32 planned points, 8 completed points, 2 blocked**. Values are derived from ticket records.
2. Open Work items and select `AF-128` to inspect Jira status, PR #41, failed CI evidence and source link.
3. In Integrations, choose `gh-del-001` and **Apply event**. Return to Overview, Work items and Notifications to see the strengthened `risk-sso`, activity, item history, and simulated Teams receipt.
4. Apply `gh-del-001` again. The delivery is suppressed as a duplicate and recorded in the delivery log.
5. In Notifications, **Simulate Teams failure and email fallback**. The primary is marked Failed, a retry is recorded, and only fallback email is marked delivered.
6. Change the Overview project filter to Client Portal. Its three tickets and empty GitHub mapping are separate from Platform.
7. Switch roles to inspect review and admin access. Amarnadh and Ravi are denied confidential reviews; Maya cannot publish templates; Kavya can.
8. As Kavya, open Administration → Template builder, create v2, adjust weights to 100%, preview the rows and publish. November remains pinned to `tpl-eng-monthly-v1`.
9. Open Performance reviews → Reports to view the finalized October example and simulated export.
10. Select **Reset demo** in the top bar to recover the original state.

## Deterministic local contracts

`src/domain/types.ts` defines users, projects, work items, risks, activities, deliveries, review records, and templates. `src/data/demo.ts` contains stable fixtures. `src/data/store.tsx` owns a single shared projection and local command handlers. `src/services/mockRepository.ts` and `src/hooks/useOverviewQuery.ts` demonstrate a typed asynchronous read contract with tenant, project and permission-aware TanStack Query keys, a loading state and a simulated error state. The initial clock never reads the browser's current time. Display dates use `Asia/Kolkata`. Source ticket status stays separate from GitHub PR/check state. Review evidence is frozen at 1 December 2026, 18:00 IST and does not absorb later demo events.

The key future backend resources are `GET /me`, `GET /projects`, `GET /sprints/{id}/overview`, `GET /work-items/{id}`, `GET /risks`, `PATCH /risks/{id}`, `GET /integrations`, `POST /integrations/github/events/replay` (demo-only in nonproduction), `GET /notifications`, `POST /notifications/test`, `GET /reports`, `POST /reports/{id}/runs`, `POST /assistant/queries`, `GET /review-cycles`, `POST /review-assignments/{id}/submit`, `POST /review-cycles/{id}/finalize`, `POST /review-cycles/{id}/reopen`, and versioned review-template endpoints. Query keys should include organization, project and permission scope, with review access isolated from general sprint data. Mutations should return audit IDs and explicit queued, processed or failed states.

## Known limitations

Local state resets on page reload. The service is an in-memory simulation; there is no live sync, OAuth, webhook verification, durable database, notification delivery, PDF generation or backend permission enforcement. The completed October export is a simulated text artifact. The production build passes; the Vite bundle emits a size warning and can be split by route during backend integration.

## Historical starter notes

The planning notes below describe the original starter and are superseded by the current demo implementation above.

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
