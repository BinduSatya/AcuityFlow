# AcuityFlow workspace

The React frontend uses the PostgreSQL-backed API at `/api/v2`. It includes the project overview, ticket board and details, sprint dashboards and retrospectives, work entries and approvals, review publication, files and exports, identity and handovers, notifications, and GitHub sync.

## Start locally

Start the backend and bootstrap its first native administrator using the [backend deployment instructions](../backend/README.md#native-api-and-hosted-deployment). Use `FRONTEND_ORIGIN=http://localhost:5173` and `COOKIE_SECURE=false` for local HTTP.

From this directory:

```sh
npm ci
npm run dev
```

Open `http://localhost:5173`. Vite forwards `/api/v2` to `http://localhost:8000`. Set `ACUITY_API_ORIGIN` in `.env` or in the shell if your backend runs at another address. Use the origin only, for example `http://localhost:18080`, without `/api/v2`. The first administrator can create a department, invite a manager, assign the manager to a department, and create a project. Managers and employees sign in after accepting their invitation tokens.

## Sign in and connect GitHub

This native workspace uses AcuityFlow email and password sign-in. On a fresh PostgreSQL database, bootstrap the first Admin with the [backend instructions](../backend/README.md#native-api-and-hosted-deployment). The Admin invites other users from **People & Projects**; each invitee accepts the one-time token and sets a password. Connecting a repository does not sign a user in with GitHub.

To connect GitHub, configure private S3 storage and either a GitHub App installation or a `GITHUB_TOKEN` for API polling in the backend environment. A GitHub App installation enables the repository picker; with a token only, enter the repository's `owner/name` and numeric GitHub repository ID manually. The native connection endpoint requires S3 even for manual entry. See [backend GitHub configuration](../backend/README.md#s3-and-github-configuration).

Sign in as an Admin, create or select a project, open **GitHub** in the sidebar, and use **Connect a repository**. Enable polling to import issues; outbound writes are a separate option. Employees and managers can open **Repositories** to see connected repositories returned within their permitted project scope. Repository issue, pull request, commit and CI tabs need additional scoped API contracts and are not exposed yet.

## Deploy to Vercel

Connect the Vercel project to the personal GitHub repository `BinduSatya/AcuityFlow` and track its `main` branch for production. Push frontend changes to `personal/main` to deploy this site. The company repository's backend workflow does not deploy the frontend; publish frontend changes to the personal repository when the site needs an update. On a Vercel Hobby project, keep the production commit authored by the GitHub account connected to the Vercel project, since Hobby deployment permissions are tied to that account.

Set the project root directory to `frontend` and `ACUITY_API_ORIGIN` to the backend's public HTTPS origin. The programmatic Vercel configuration rewrites `/api/v2/*` to that origin. Configure `FRONTEND_ORIGIN` on the backend to match the exact frontend origin and enable `COOKIE_SECURE` for HTTPS.

The browser communicates through the frontend origin, so it can read the native CSRF cookie and send the session cookie on API requests. Review images and export downloads go through the authenticated native API.

GitHub configuration appears for authorized administrators. Once a repository allows outbound sync, an authorized actor can use **Sync issue to GitHub** from an eligible work item's details. The GitHub page shows polling progress and offers conflict resolution.

## Verify

```sh
npm test
npm run build
```
