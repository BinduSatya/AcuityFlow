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

Vercel functions only provide temporary `/tmp` storage. Set a stable backend `SESSION_SIGNING_SECRET` for the signed session cookie and configure the backend's private S3 JSON state for accounts, memberships and revocation versions as described in [backend setup](../backend/README.md#shared-json-state-for-the-vercel-demo). Uploaded attachment bytes and generated export files still need separate durable storage for reliable downloads.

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

The frontend uses React Router hash routes on the Vite host. The signed-in default is Overview, and a link like `http://localhost:5173/#/tickets/t-142` opens the ticket detail for an authorised account. A browser refresh preserves the hash route and rechecks the backend session. See the [route and API map](../docs/frontend-route-map.md) for all workspace pages.

### Sign-in

The sign-in form appears when there is no active session, including on workspace deep links. It offers these actions.

- **Sign in to the local demo backend:** enter an account email and password, then choose **Sign in**. The form calls `POST /api/v1/auth/login`.
- **Sign in with GitHub:** first sign in with an existing AcuityFlow account and choose **Link GitHub** in the workspace header. Future sign-ins can use **Continue with GitHub**. The backend GitHub App client ID, secret and callback URL must be configured; see [GitHub sign-in setup](../docs/github-sign-in.md).
- **Accept a local invitation:** an administrator can issue a one-time demo invitation token. The invited person enters the token, email and a new password here. This calls `POST /api/v1/invitations/{token}/accept`.
- **Local password reset:** request a development reset token for an email, then enter that token and a new password. This calls the password reset request and completion APIs.

For the seeded walkthrough, use the emails and shared password in [Local demo sign-ins](#local-demo-sign-ins). Invitation and reset controls are local development tools; they do not send email.

### Workspace header and session

The signed-in workspace shows the account and role. Sign out calls `POST /api/v1/auth/logout` and returns to the sign-in form. Admin accounts with multiple memberships can use the organisation selector in `/#/admin`, which calls `POST /api/v1/auth/switch-organisation`.

### Admin directory and project setup

- **Directory** (`/#/directory`) lists employees and issues local invitation tokens.
- **Administration** (`/#/admin`) creates manual projects with a name, IANA timezone, work calendar, primary manager and initial member.

### Project overview (`/#/overview`)

The **Project** selector lists the projects visible to the current account. Overview shows project totals for all tickets, open work, work completed today and active sprint progress. Select `/#/projects` to browse accessible projects.

Managers and administrators can run the local daily check-in and daily-report jobs from this area. Contributors can read their own generated check-in/report information but cannot run those jobs.

### Check-ins and reports (`/#/daily`)

When a draft exists for the selected project and date, **My draft check-in** lets the signed-in employee edit a summary and submit it. The latest report shows check-in state, open tickets, blocked tickets and tickets completed today. These records are scoped to the signed-in employee and selected project.

### Grounded local assistant (`/#/assistant`)

The **Grounded local assistant** accepts questions about blocked tickets, today's completions, personal tasks and sprint status. It returns an answer with source identifiers and the deterministic local mode. For manual projects, the panel also supports a proposed ticket status action. The user must review and explicitly confirm or dismiss the proposal; a proposal is not applied automatically.

### Reviews (`/#/reviews`)

The **Reviews** panel is used for self-reviews, manager reviews and the review lifecycle.

- Contributors complete their assigned form fields, save responses, attach evidence when permitted, and submit the form.
- Managers review their assigned contributors and submit scores and rationale. They can use evidence backed field drafts.
- Managers and administrators can create review cycles and customize published templates.
- An independent administrator approves and publishes the result. Administrators can also resolve reviewer exceptions, reassign reviewers, correct published results, inspect result history and export review results or cycles as PDF, DOCX or XLSX.

The visible controls change with the role and assignment. A person only sees review assignments and actions allowed by the backend.

### Leave (`/#/leave`)

The **Leave** panel lists the current employee's leave requests and allows a contributor or manager to request leave, cancel a pending request, or request cancellation of an approved request. Managers and administrators can approve or reject pending requests and decide cancellation requests for other employees. The form uses the configured work calendar and shows request state.

### Sprints (`/#/sprints`)

The **Sprints** panel is scoped to the selected project. It shows sprint state, committed/done/blocked ticket facts, remaining and burned minutes, employee capacity, approved leave impact and stored burndown snapshots.

Contributors can update remaining effort for tickets assigned to them. Project managers and administrators can create manual sprints, commit tickets, set capacity, start a sprint, capture a daily snapshot and close a sprint with an exception reason when needed. Managers can also read the team retrospective summary. Sprint controls are unavailable where the current account lacks project management access.

### My work and retrospectives

**My Work** (`/#/history`) contains the employee's evidence timeline. **Retrospectives** (`/#/retros`) lists current retrospectives and assigned actions. An employee can start a retrospective for an active or recently ended sprint, save shared achievements and a private reflection, submit it after the sprint ends, and mark owned actions complete.

### Tickets (`/#/tickets`)

The ticket list and board (`/#/board`) open ticket detail at `/#/tickets/{ticketId}`. An employee can update authorised tickets within their project and provider permissions.

Manual tickets also expose inline details and actions:

- assign or unassign an employee;
- read existing comments and add a comment;
- read dependencies and, for managers/admins, add or remove a blocking dependency;
- create a new manual ticket when the selected project is manual;
- propose a status change through the assistant and confirm it after reviewing the consequence.

On a simulated project, **Sync now (simulated)** refreshes fixture tickets. An authorised manager or administrator can use **Send ticket changes** to apply queued simulated writes and see any conflicts.

## Verify

```powershell
npm test
npm run build
```

The default seeded walkthrough uses simulated GitHub records, local notifications and the deterministic assistant. See the [provider capability matrix](../docs/provider-capabilities.md) for separately configured live connections.
