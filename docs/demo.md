# Eight-account local walkthrough

Start the backend and frontend as described in [frontend/README.md](../frontend/README.md#start-locally). Open `http://localhost:5173` and sign in with any of the eight accounts listed there. All use `AcuityFlowDemo!2026` in the default development scenario.

1. Sign in as **Alex (Admin)** to see both projects, manage project onboarding, review cycles, reviewer exceptions and exports.
2. Sign in as **Priya (Manager)** to see Nova Demo. Review its tickets and sprint, and inspect assigned contributor reviews. Internal Operations is outside her project scope.
3. Sign in as **Daniel (Manager)** to see Internal Operations. Assign its manual tickets to contributors and use the sprint and review workflows. Nova Demo is outside his project scope.
4. Sign in as **Mira, Leo, Sam, Taylor or Jordan (Contributor)**. Each can switch between both projects, has an assigned ticket in each, and can open the December self-review for both managers. Try an assigned manual ticket status change, a leave request, My Work, and the review form.
5. Sign out before trying the next account. Changes persist in the backend runtime JSON; reloading the browser does not reset them.

The backend data source is `backend/data/seed/acuityflow_demo_8_users.json`. The frontend has no fixture data or role switcher. GitHub activity and external delivery remain local simulations.
