# AcuityFlow live workspace

The frontend reads users, projects, tickets, reviews and other workspace data from the backend API. It has no mock mode or local fixture data.

## Start locally

In one PowerShell terminal:

```powershell
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The frontend calls `http://localhost:8000/api/v1` by default. Set `VITE_API_BASE_URL` only if the backend runs elsewhere. The backend uses `backend/data/seed/acuityflow_demo_8_users.json` on first start and saves changes in `backend/data/runtime/state.json`.

## Deploy the frontend to Vercel

Set the Vercel project root directory to `frontend`. The included `vercel.json` forwards `/api/v1/*` to `https://acuity-flow-rouge.vercel.app/api/v1/*`. Production builds call `/api/v1` on the frontend's own origin, regardless of `VITE_API_BASE_URL` in the Vercel dashboard. This keeps the `af_session` and `af_csrf` cookies available to the frontend. Redeploy after adding this file. Set backend `FRONTEND_ORIGIN` to the deployed frontend origin, without a trailing slash.

The backend's current JSON runtime uses one in-memory snapshot and a local file. Vercel functions only provide temporary `/tmp` storage, so sessions and data can disappear or differ between requests. A reliable JSON-only deployment needs one backend process with persistent disk; point the rewrite destination at that backend when it is available. Until then, the Vercel backend is suitable only for a temporary smoke test.

## Local demo sign-ins

All eight accounts use the development-only password **`AcuityFlowDemo!2026`**.

| Role | Name | Email | Project access |
| --- | --- | --- | --- |
| Admin | Alex Morgan | `admin@example.test` | Both projects |
| Manager | Priya Shah | `priya@example.test` | Manages Nova Demo |
| Manager | Daniel Lee | `daniel@example.test` | Manages Internal Operations |
| Contributor | Mira Rao | `mira@example.test` | Both projects |
| Contributor | Leo Chen | `leo@example.test` | Both projects |
| Contributor | Sam Patel | `sam@example.test` | Both projects |
| Contributor | Taylor Kim | `taylor@example.test` | Both projects |
| Contributor | Jordan Wells | `jordan@example.test` | Both projects |

Each contributor has a ticket in each project, a historical assignment to both managers, and a December self-review for each manager. Priya and Daniel each manage a different project and have reviewer assignments for their respective work. The backend enforces project and review permissions; the frontend derives the signed-in name, role and visible projects from the session API.

The shared password is for this local development scenario only. It is not stored in frontend source or in the seed JSON. On first start, the backend hashes it into the gitignored runtime file. To use another password, set `DEMO_PASSWORD` before the first backend start. See [backend setup](../backend/README.md) for reset instructions if a runtime file already exists.

## Demo people, responsibilities and walkthroughs

This seed represents one small organization with two separate projects. Use a private browser window or log out between walkthroughs so that the session cookie does not carry the previous person's permissions into the next scenario.

### Alex Morgan - administrator

Login: `admin@example.test`

Alex is the organization administrator. Alex can see both **Nova Demo** and **Internal Operations**, inspect users, memberships, projects, assignments and audit information, and perform organization-level administration. Alex is the account to use when checking the complete workspace or diagnosing why another account cannot see an item.

Start with Alex by opening the overview and confirming that both projects and all eight users are present. Then inspect the project and people views, review the audit/activity history, and verify that the managers are separated by project. Use Alex to validate configuration and access; day-to-day ticket ownership belongs to the managers and contributors.

### Priya Shah - Nova Demo manager

Login: `priya@example.test`

Priya owns **Nova Demo**. Priya plans work for that project, assigns and reviews contributor work, monitors progress, and provides feedback through the review workflow. Priya should not manage Internal Operations as its project manager.

Start with Priya by opening the project dashboard, checking the current Nova Demo tickets, and reviewing each contributor's assignment and status. Assign or update work when appropriate, open the contributor review area, complete the December review cycle, and use the activity history to confirm the changes. This is the best account for testing manager-only project and review actions.

### Daniel Lee - Internal Operations manager

Login: `daniel@example.test`

Daniel owns **Internal Operations**. Daniel is responsible for the internal runbook, delivery checklist, access procedure, support handoff and onboarding work represented in that project. Daniel assigns work, tracks delivery, and reviews the contributors working on Internal Operations.

Start with Daniel by selecting Internal Operations and checking its six work items. Review ownership and statuses, update assignments or progress, and complete the manager review flow for the contributors. Confirm that Nova Demo manager controls are not available to Daniel; this demonstrates the project boundary enforced by the backend.

### Mira Rao - contributor

Login: `mira@example.test`

Mira is an individual contributor with work in both projects. Contributors execute assigned tickets, keep status and notes current, and complete their self-review. They do not administer the organization or manage other people's work.

Start with Mira by opening the personal work view, checking assigned tickets in Nova Demo and Internal Operations, and updating progress as work moves forward. Open the self-review flow, answer the review prompts for the current cycle, and submit it. Use Mira to verify that a contributor can work across both projects while manager and admin controls remain unavailable.

### Leo Chen - contributor

Login: `leo@example.test`

Leo follows the same contributor workflow as Mira: complete assigned work in both projects, keep ticket state accurate, and submit the self-review. Use Leo when checking that contributor permissions are consistent across accounts and that manager feedback is visible for the correct project.

### Sam Patel - contributor

Login: `sam@example.test`

Sam works as a contributor across both projects. Start by reviewing Sam's assigned tickets, make a small status or progress update, and submit the self-review. This account is useful for testing the normal employee path after a manager has assigned work.

### Taylor Kim - contributor

Login: `taylor@example.test`

Taylor is another cross-project contributor. Use Taylor to walk through the complete employee cycle: sign in, inspect the overview, open assigned work, update progress, read manager review information, and submit the self-review. Comparing Taylor's view with Priya's or Daniel's shows the difference between executing work and managing it.

### Jordan Wells - contributor

Login: `jordan@example.test`

Jordan contributes to both projects and follows the same employee workflow. Use Jordan to test a clean contributor session, verify that both project assignments load, and confirm that changes made by a manager appear in the contributor's workspace.

## Recommended end-to-end test order

1. Sign in as Alex and confirm the organization, both projects and all eight accounts.
2. Sign in as Priya and manage or review Nova Demo work.
3. Sign in as Daniel and manage or review Internal Operations work.
4. Sign in as Mira, Leo, Sam, Taylor or Jordan and complete the contributor workflow: inspect assigned tickets, update progress, and submit a self-review.
5. Return to the relevant manager account and verify the contributor update and review submission.
6. Return to Alex and inspect the resulting activity or audit entries.

If a change does not appear immediately, refresh the page after saving. The frontend is live-only: it reads and writes through the backend API, and the backend applies the role and project permissions.

## Frontend pages and routes

The current frontend is a single-page application. It does not use a client-side router, so every screen is rendered at the root route:

`http://localhost:5173/`

The sign-in screen and the signed-in workspace are two states of that same route. The sections below are workspace pages in the product sense, but they are rendered as panels on `/` rather than separate URLs. A full browser refresh keeps the same route and asks the backend for the current session again.

### 1. Sign-in page - `/`

This is the first screen when there is no active `af_session` cookie. It contains:

- **Sign in to the local demo backend:** enter an account email and password, then choose **Sign in**. The form calls `POST /api/v1/auth/login`.
- **Accept a local invitation:** an administrator can issue a one-time demo invitation token. The invited person enters the token, email and a new password here. This calls `POST /api/v1/invitations/{token}/accept`.
- **Local password reset:** request a development reset token for an email, then enter that token and a new password. This calls the password reset request and completion APIs.

For the seeded walkthrough, use the emails and shared password in [Local demo sign-ins](#local-demo-sign-ins). Invitation and reset controls are local development tools; they do not send email.

### 2. Workspace header and session area - `/`

After login, the header shows **AcuityFlow live workspace**, the signed-in person's name and role, and a **Sign out** button. Sign out calls `POST /api/v1/auth/logout` and returns to the sign-in state. If the account belongs to more than one organization, an organization selector is shown and calls `POST /api/v1/auth/switch-organisation`.

### 3. Admin directory and project setup - `/` (admin only)

Administrators see two setup panels near the top of the workspace:

- **Directory invitations:** lists employees who have not been invited and issues a single-use local invitation token.
- **Create manual project:** creates a project with a name, IANA timezone, work calendar, primary manager and an initial member.

These panels are hidden for managers and contributors. The backend still enforces the same restriction if a request is attempted outside the UI.

### 4. Project overview - `/`

The **Project** selector loads the projects visible to the current account. Selecting a project refreshes its live dashboard, tickets, check-ins, reports, sprints and related history. The overview card shows the local date, total tickets, open tickets, completed-today count, tickets ageing beyond 24 hours and active sprint completion.

Managers and administrators can run the local daily check-in and daily-report jobs from this area. Contributors can read their own generated check-in/report information but cannot run those jobs.

### 5. Check-in and report panel - `/`

When a draft exists for the selected project and date, **My draft check-in** lets the signed-in employee edit a summary and submit it. The latest report shows check-in state, open tickets, blocked tickets and tickets completed today. These records are scoped to the signed-in employee and selected project.

### 6. Grounded local assistant - `/`

The **Grounded local assistant** accepts questions about blocked tickets, today's completions, personal tasks and sprint status. It returns an answer with source identifiers and the deterministic local mode. For manual projects, the panel also supports a proposed ticket status action. The user must review and explicitly confirm or dismiss the proposal; a proposal is not applied automatically.

### 7. Reviews - `/`

The **Reviews** panel is used for self-reviews, manager reviews and the review lifecycle.

- Contributors complete their assigned form fields, save responses, attach evidence when permitted, and submit the form.
- Managers review their assigned contributors, add scores and rationale, use evidence-backed field drafts, approve results and publish them.
- Managers and administrators can create review cycles and customize published templates.
- Administrators can resolve reviewer exceptions, reassign reviewers, correct published results, inspect result history and export review results or cycles as PDF, DOCX or XLSX.

The visible controls change with the role and assignment. A person only sees review assignments and actions allowed by the backend.

### 8. Leave - `/`

The **Leave** panel lists the current employee's leave requests and allows a contributor or manager to request leave, cancel a pending request, or request cancellation of an approved request. Managers and administrators can approve or reject pending requests and decide cancellation requests for other employees. The form uses the configured work calendar and shows request state.

### 9. Sprints - `/`

The **Sprints** panel is scoped to the selected project. It shows sprint state, committed/done/blocked ticket facts, remaining and burned minutes, employee capacity, approved leave impact and stored burndown snapshots.

Contributors can update remaining effort for tickets assigned to them. Project managers and administrators can create manual sprints, commit tickets, set capacity, start a sprint, capture a daily snapshot and close a sprint with an exception reason when needed. Managers can also read the team retrospective summary. Sprint controls are unavailable where the current account lacks project management access.

### 10. My work and retrospectives - `/`

The **My Work and retrospectives** panel contains the employee's evidence timeline, available sprint retrospectives and assigned retrospective actions. An employee can start a retrospective for an active or recently ended sprint, save manager-shared achievements and a private reflection, submit it after the sprint ends, and mark owned retrospective actions complete.

### 11. Ticket list and ticket details - `/`

The ticket list appears at the bottom of the selected project workspace. Each ticket shows its title, status, severity and version. An employee can mark an assigned ticket done; manual-project tickets can be updated according to the account's project permissions.

Manual tickets also expose inline details and actions:

- assign or unassign an employee;
- read existing comments and add a comment;
- read dependencies and, for managers/admins, add or remove a blocking dependency;
- create a new manual ticket when the selected project is manual;
- propose a status change through the assistant and confirm it after reviewing the consequence.

Simulated-provider projects show **Run simulated sync** for managers and administrators. It applies queued local writes and reports applied changes and conflicts. No external GitHub, email or AI service is contacted by this demo.

### Route and API summary

| Frontend surface | Browser route | Main backend resources |
| --- | --- | --- |
| Sign-in, invitation and reset | `/` | `/me`, `/auth/login`, `/auth/logout`, `/invitations`, `/auth/password-reset/*` |
| Admin directory and projects | `/` | `/employees`, `/invitations`, `/projects`, `/work-calendars` |
| Project overview and tickets | `/` | `/projects`, `/dashboard`, `/tickets`, `/integrations` |
| Check-ins and reports | `/` | `/checkins`, `/reports`, `/jobs/run-now` |
| Assistant and actions | `/` | `/ai/messages`, `/ai/actions/proposals/*` |
| Reviews | `/` | `/reviews`, `/review-forms`, `/review-cycles`, `/review-templates`, `/exports` |
| Leave | `/` | `/leaves` |
| Sprints | `/` | `/sprints`, `/sprints/{id}/tickets`, `/sprints/{id}/capacity` |
| Retrospectives and evidence | `/` | `/evidence`, `/retrospectives`, `/retro-actions` |

The browser route intentionally remains `/`; the API paths in the table are backend paths under the configured API base URL, which defaults to `http://localhost:8000/api/v1`.

## Verify

```powershell
npm test
npm run build
```

The backend still uses simulated provider records. No GitHub, email or AI service receives requests from this local walkthrough.
