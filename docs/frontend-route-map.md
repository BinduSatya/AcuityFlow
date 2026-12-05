# Frontend page and API route map

The [product requirements](product-requirements.md) describe the hackathon scope and the full product baseline.

The Vite frontend uses React Router hash routes. The signed-in default is Overview. A deep link such as `/#/tickets/t-142` preserves the ticket path across refresh and renders the sign-in form while signed out. The active workspace calls `/api/v2`. Legacy `/api/v1` flows remain documented in the backend API and are not the active frontend.

| Page | Frontend route | Backend routes used |
| --- | --- | --- |
| Sign-in and session | Current URL while signed out | `GET /me`, `POST /auth/login`, `POST /auth/logout`, invitation acceptance and password reset |
| Overview | `/#/overview` | `GET /projects`, `GET /tickets`, `GET /dashboard?project_id=`, `GET /checkins?project_id=`, `GET /reports?project_id=` |
| Projects | `/#/projects` | `GET /projects`, `GET /tickets` |
| Board | `/#/board` | `GET /tickets`, `POST /projects/{id}/sync` to refresh simulated tickets, `POST /integrations/{id}/sync` to apply queued simulated writes |
| Ticket list and detail | `/#/tickets`, `/#/tickets/{id}` | `GET/POST /tickets`, `GET/PATCH /tickets/{id}`, `GET/POST /tickets/{id}/comments`, `PUT /tickets/{id}/assignees`, `GET/POST/DELETE /tickets/{id}/dependencies`, `GET/POST /worklogs` |
| Sprint and capacity | `/#/sprints` | `GET/POST /sprints`, `GET /sprints/{id}`, tickets, capacity, burndown, snapshots, start and close routes |
| Check-ins and reports | `/#/daily` | `GET /checkins`, `POST /checkins/{id}/submit`, `GET /reports`, `POST /jobs/run-now` |
| Retrospectives | `/#/retros` | `GET/POST /retrospectives`, response and submit routes, `GET /retro-actions`, `PATCH /retro-actions/{id}` to complete an assigned action |
| Reviews | `/#/reviews?review=<id>&publication=<id>` | `/api/v2` review listing, typed templates, cycle setup, self and manager forms, Admin scoring, workflow recovery, scoped evidence and goal history, revision-bound publication and acknowledgment, private individual and filtered cycle exports |
| Leave | `/#/leave` | `GET/POST /leaves`, decision, cancel and cancellation decision routes |
| My work | `/#/history` | `GET /evidence` |
| Assistant | `/#/assistant` | `POST /ai/messages`, action proposal, confirm and dismiss routes |
| Notifications | `/#/notifications` | `GET /notifications`, `POST /notifications/{id}/read` |
| Directory (Admin) | `/#/directory` | `GET/POST /employees`, `POST /invitations` |
| Administration (Admin) | `/#/admin` | `GET /integrations`, `POST /integrations/{id}/sync`, `GET /work-calendars`, `POST /projects`, `POST /auth/switch-organisation` |

Manual ticket comments, assignment and dependencies are displayed where allowed. A simulated ticket can queue an authorised status change, which requires simulated sync before the visible state changes. The API can also write to a configured [write-enabled GitHub connection](provider-capabilities.md).

## Remaining handbook workflows

- The GitHub API can connect a known owner/repository and verify employee account proof. The frontend still needs live onboarding, identity/repository discovery and a complete issue write flow. Jira and Azure DevOps are deferred.
- The dashboard API does not expose repository names, spillover labels or per-person workload rankings.
- Ticket detail has a worklog create form. Worklog editing and revision history are available through the API and still need controls in ticket detail. The complete ticket timeline, assigning actor, linked PRs and bugs also remain open.
- Team sprint outcomes and versioned closure records are available through the API. The sprint screen still needs the complete interactive chart and workbook drill-down.
- Manager assignment of retrospective actions and review of their audit history are available through the API. The retrospective screen currently lets an owner mark an action done.
- Notification channel preferences and delivery configuration have no backend routes.
- Check-in draft saving and manager correction requests have no backend routes.
