# AcuityFlow workspace

The React frontend uses the PostgreSQL-backed API at `/api/v2`. It includes the project overview, ticket board and details, sprint dashboards and retrospectives, work entries and approvals, review publication, files and exports, identity and handovers, notifications, and GitHub sync.

## Start locally

Start the backend and bootstrap its first native administrator using the [backend deployment instructions](../backend/README.md#native-api-and-hosted-deployment). Use `FRONTEND_ORIGIN=http://localhost:5173` and `COOKIE_SECURE=false` for local HTTP.

From this directory:

```sh
npm ci
npm run dev
```

Open `http://localhost:5173`. Vite forwards `/api/v2` to `http://localhost:8000`. Set `ACUITY_API_ORIGIN` in `.env` or in the shell if your backend runs at another address. The first administrator can create a department, invite a manager, assign the manager to a department, and create a project. Managers and employees sign in after accepting their invitation tokens.

## Deploy to Vercel

Set the project root directory to `frontend` and `ACUITY_API_ORIGIN` to the backend's public HTTPS origin. The programmatic Vercel configuration rewrites `/api/v2/*` to that origin. Configure `FRONTEND_ORIGIN` on the backend to match the exact frontend origin and enable `COOKIE_SECURE` for HTTPS.

The browser communicates through the frontend origin, so it can read the native CSRF cookie and send the session cookie on API requests. Review images and export downloads go through the authenticated native API.

GitHub configuration appears for authorized administrators. Once a repository allows outbound sync, an authorized actor can use **Sync issue to GitHub** from an eligible work item's details. The GitHub page shows polling progress and offers conflict resolution.

## Verify

```sh
npm test
npm run build
```
