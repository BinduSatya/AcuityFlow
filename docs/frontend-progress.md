# Frontend progress — 4 December 2026

The active frontend is `frontend/src/app/LiveWorkspace.tsx` and its live feature components. It reads session, directory, project, ticket, sprint, leave, report, review and evidence data from the backend API. The former mock app, frontend fixture data and local role switcher have been removed. The backend JSON seed is the single source for the eight walkthrough accounts and their project memberships.

The live workspace includes role-scoped project and ticket views, manual ticket actions, leave and sprint workflows, check-in/report runs, an assistant, evidence and retrospectives, and review workflows. The backend still uses simulated provider activity and local notifications. Full production integrations and some requested screens remain pending; see [backend progress](backend-progress.md).

Verification: `npm.cmd test` checks the eight-account backend seed topology, `npm.cmd run build` checks the frontend bundle, and `backend/tests/test_demo_accounts.py` signs in as each account through the API and checks role and project access.
