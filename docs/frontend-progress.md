# Frontend progress — 5 December 2026

The active frontend is `frontend/src/app/LiveWorkspace.tsx` and its live feature components. It reads session, directory, project, ticket, sprint, leave, report, review and evidence data from the backend API. The former mock app, frontend fixture data and local role switcher have been removed. The backend JSON seed is the single source for the eight walkthrough accounts and their project memberships.

The live workspace includes role-scoped project and ticket views, manual ticket actions, leave and sprint workflows, check-in/report runs, an assistant, evidence and retrospectives, and the native /api/v2 review workflow. Reviews include filtered cycle progress, overdue and missing reviewer status, named manager and project assignments, resumable drafts, corrective returns, authorized deadline and reviewer recovery, configurable template scoring, scoped evidence, goals, revision links, acknowledgments, and private exports. The backend still uses simulated provider activity and local notifications. See [backend progress](backend-progress.md) for remaining external acceptance.

Verification: frontend tests and the production build pass. A Chromium run against a disposable seeded PostgreSQL API covered both manager assignments, saved draft recovery, Admin scoring and publication, employee publication deep link and durable acknowledgment.
