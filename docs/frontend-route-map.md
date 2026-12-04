# Frontend page and API route map

The handbook's hackathon scope is the implementation baseline. Product requirements beyond current backend capabilities are listed below rather than shown as working actions.

The frontend uses hash routes so deep links work with the current static Vite host. Example: `/#/tickets/t-142`.

| Page | Frontend route | Backend routes used |
| --- | --- | --- |
| Overview | `/#/overview` | `GET /projects`, `GET /tickets`, `GET /dashboard?project_id=`, `GET /checkins?project_id=`, `GET /reports?project_id=` |
| Projects | `/#/projects` | `GET /projects`, `GET /tickets` |
| Board | `/#/board` | `GET /tickets`, `POST /integrations/{id}/sync` for a simulated connection |
| Ticket list and detail | `/#/tickets`, `/#/tickets/{id}` | `GET/POST /tickets`, `GET/PATCH /tickets/{id}`, `GET/POST /tickets/{id}/comments`, `PUT /tickets/{id}/assignees`, `GET/POST/DELETE /tickets/{id}/dependencies`, `GET/POST /worklogs` |
| Sprint and capacity | `/#/sprints` | `GET/POST /sprints`, `GET /sprints/{id}`, tickets, capacity, burndown, snapshots, start and close routes |
| Check-ins and reports | `/#/daily` | `GET /checkins`, `POST /checkins/{id}/submit`, `GET /reports`, `POST /jobs/run-now` |
| Retrospectives | `/#/retros` | `GET/POST /retrospectives`, response and submit routes, `GET/PATCH /retro-actions` |
| Reviews | `/#/reviews` | Review cycles, templates, assignments, forms, results, approvals, evidence and export routes |
| Leave | `/#/leave` | `GET/POST /leaves`, decision, cancel and cancellation decision routes |
| My work | `/#/history` | `GET /evidence` |
| Assistant | `/#/assistant` | `POST /ai/messages`, action proposal, confirm and dismiss routes |
| Notifications | `/#/notifications` | `GET /notifications`, `POST /notifications/{id}/read` |
| Directory (Admin) | `/#/directory` | `GET/POST /employees`, `POST /invitations` |
| Administration (Admin) | `/#/admin` | `GET /integrations`, `POST /integrations/{id}/sync`, `GET /work-calendars`, `POST /projects` |

Manual ticket comments, assignment and dependencies are displayed only when the backend supports those actions. A simulated provider ticket can queue an authorised status change, which still requires simulated sync before its visible state changes.

## Backend gaps against the full handbook

- Creating a live GitHub, Jira or Azure DevOps connection and importing provider identities or repositories have no backend routes.
- The dashboard API does not expose repository names, spillover labels or per-person workload rankings.
- Ticket detail has no status timeline, assigning actor, PR or bug route.
- Notification channel preferences and delivery configuration have no backend routes.
- Check-in draft saving and manager correction requests have no backend routes.

The UI does not present these as working operations.
