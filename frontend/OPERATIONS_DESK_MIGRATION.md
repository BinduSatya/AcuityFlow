# Operations Desk migration notes

> Historical audit of the earlier teal/rail pass. The current design contract and contributor guide are in `MIDNIGHT_SAPPHIRE_IMPLEMENTATION.md`; the rail and teal palette described below have been superseded.

## Verified frontend baseline

- Stack: React 19, Vite 7, MUI 7, React Router 7 (`HashRouter`), TanStack Query 5. No chart package or end-to-end browser test runner is declared.
- Routing lives in `src/app/LiveWorkspace.tsx`. Routes are view paths rather than a `<Routes>` tree. Existing URLs remain valid: `/overview`, `/my-work`, `/actions`, `/chat`, `/work-items`, `/sprints`, `/repositories`, `/work-entries`, `/reviews`, `/history`, `/directory`, `/integrations`, plus the aliases in `LiveWorkspace.tsx`.
- The current actor comes from `/me`; `can(actor, permission)` reads permission codes supplied by the server. UI gating is not a substitute for backend authorization.
- Project context comes from `/projects`; work-item detail URLs resolve their own project. Reviews and repository directory are not forced into the selected delivery project.

## Route and API inventory

| View | Main read paths | Relevant permission / scope |
|---|---|---|
| Overview | `/projects/{id}/work-items`, `/projects/{id}/sprints` | `work.read`, selected project |
| My Work | `/projects/{id}/my-work-items`, `/work-entries` | `work.read`, selected project and own records |
| Inbox (`/actions`) | `/work-entries`; notifications are also read in Records | `work.read`; approval controls require `work.approve` and project manager/admin checks |
| Work Items | `/projects/{id}/work-items`, `/work-items/{id}`, `/work-item-categories` | `work.read`; creation/editing require `work.write`; management actions have additional checks |
| Sprints | `/projects/{id}/sprints`, `/sprints/{id}/worksheet`, `/sprints/{id}/items` | `work.read`; manager controls use project membership |
| Repositories | GitHub connection and repository endpoints | all permitted repositories; personal account endpoints are separate |
| Work Entries | `/work-entries`, `/projects/{id}/work-items`, `/projects/{id}/sprints` | `work.read`, `work.write`, `work.approve` as applicable |
| Evidence | `/evidence?project_id={id}` | `ai.read`, project scoped |
| Reviews | `/reviews`, `/reviews/{id}`, review templates/cycles | `review.read`; further self, feedback, formal and publish permissions are checked per action |
| Integrations | GitHub status and connection paths; Google Chat configuration | personal GitHub account versus manager/admin project settings |
| People & Projects | `/users`, `/org-units`, `/roles`, project memberships | `project.manage`, `org.manage`, `rbac.manage` as applicable |

API paths above are frontend calls observed in source. This inventory does not assert that any actor can read every endpoint or that server behavior has been independently verified.

## Foundation changes in this pass

- Light/dark semantic theme tokens, MUI colors and restrained geometry; System/Light/Dark preference with pre-paint initialization.
- Compact desktop rail, skip link and Inbox header entry; original URLs and aliases preserved.
- Work Items now opens in a table. Board remains accessible with `?view=board`, including detail links; filters and mutations still use existing components and API calls.
- Project overview header is compact and uses live project data.

## Open verification and next phases

- Check sprint scope, burndown and capacity definitions against backend data before changing calculations.
- Audit employee, manager and admin variants using real test accounts. The existing integration route is visible with `work.read`; project configuration is gated deeper in the component. Confirm intended ownership and server enforcement.
- Migrate the remaining screen layouts and shared controls, then verify mobile reflow, keyboard flows, both themes, contrast and review privacy in a browser. No browser screenshot or role-specific end-to-end check was available in this pass.
- The production bundle still triggers Vite's 500 kB chunk warning; measure before splitting more routes.
