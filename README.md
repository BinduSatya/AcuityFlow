# hackathon-2026-panchatantra
BizAcuity Hackathon 2026 - Panchatantra

## Run the backend in Docker

Copy `.env.example` to `.env`, fill in the five password values, and run `docker compose up --build -d --wait`. FastAPI listens on `http://localhost:8000`. Compose starts PostgreSQL 16 with pgvector, applies the Alembic migrations, and starts the API and scheduler. See the [backend deployment instructions](backend/README.md#docker-deployment).

## Product scope and delivery status

- [Product requirements, hackathon scope, workbook mappings, and Rishendra's delivery gates](docs/product-requirements.md)
- [Current backend implementation status and known gaps](docs/backend-progress.md)
- [Local demo walkthrough](docs/demo.md)
- [Native PostgreSQL demo accounts and walkthrough](docs/native-demo.md)

## GitHub onboarding and work flow (`/api/v2`)

The active frontend and all steps below use the native PostgreSQL `/api/v2` API. The
GitHub App's user authorization is now available to **Admin, Manager, and Employee**
accounts. Each person connects their own GitHub account. A GitHub email match never
silently links accounts.

### New user and sign-in

1. An Admin invites a person through **People & Projects**. The person opens **Accept
   invitation**, enters the one-time token and creates a password. The Admin also
   gives them project membership where required. The first Admin is bootstrapped as
   described in [backend setup](backend/README.md#native-api-and-hosted-deployment).
2. Sign in with the AcuityFlow email and password, open **GitHub**, and select
   **Connect GitHub**. Approve the GitHub App user authorization. AcuityFlow binds the
   stable GitHub user ID to this native account and stores encrypted renewable tokens
   in PostgreSQL. The same GitHub account cannot be linked to two AcuityFlow users.
3. On later visits, choose **Sign in with GitHub**. This works only after step 2; a
   previously unlinked GitHub account cannot create an AcuityFlow account. Use
   **Disconnect** in the GitHub page to remove the local link and tokens. The GitHub
   account settings can revoke the App authorization as well.

Configure `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`,
`GITHUB_TOKEN_ENCRYPTION_KEY`, and `GITHUB_CALLBACK_URL` on the backend. The callback
must be the same-origin `/api/v2/auth/github/callback` URL registered in the GitHub
App. For a local backend, use
`http://localhost:8000/api/v2/auth/github/callback`. Apply migration
`0012_github_users` before enabling the flow. Keep the encryption key stable and
secret; changing it requires every user to reconnect. The installed App needs the
repository permissions for the actions users will perform, and each GitHub user must
also have access to the repository. See [backend GitHub configuration](backend/README.md#s3-and-github-configuration).

Set `GITHUB_APP_SLUG` (the `acuityflow` in `https://github.com/apps/acuityflow`) to
combine installing and connecting. If a user has no App installation after **Connect
GitHub**, the backend sends them to GitHub's install page, where they choose their
repositories. In the GitHub App, set **Setup URL** to `/api/v2/github/setup` on the
frontend origin, tick **Redirect on update**, and leave **Request user authorization
(OAuth) during installation** off. The GitHub page also shows **Manage repository
access**. The full user guide is in [docs/github-user-onboarding.md](docs/github-user-onboarding.md).

### Repositories, issues, pull requests, and assignments

1. Install the GitHub App on the desired personal or organization repositories.
   Every connected user sees the installations and repositories available to their
   GitHub authorization in **GitHub**. This list is independent of AcuityFlow project
   membership. GitHub checks both the user's access and the App's permissions.
2. Choose a repository and **Issues** to see and create GitHub issues, add comments,
   close/reopen, and set GitHub assignees by login. Choose **Pull requests** to create
   a PR from an existing head branch with changes to a base branch, comment,
   close/reopen, submit a review, request reviewers, or set its GitHub assignees.
   Creating a PR does not create or push a branch; do that in GitHub or Git first.
3. To bring GitHub issues into an AcuityFlow project, an **Admin** connects that
   repository from the project-specific GitHub settings and enables polling. This
   requires the backend GitHub App installation token or `GITHUB_TOKEN`, S3 storage,
   and optionally a signed issue webhook. Choose **Poll GitHub now** for the initial
   import. Automatic polling runs every six hours when enabled. Imported issues become
   native work items in that project; only project members can see them there.
4. In **Work Items**, a permitted person can create a local ticket. A project Manager
   or Admin can assign a project member. If outbound sync is enabled, an authorized
   person selects **Sync issue to GitHub** to create or update the GitHub issue. The
   job result shows its GitHub issue number. An Admin resolves local/provider conflicts
   in the project's GitHub settings. A local save alone does not publish to GitHub.

**AcuityFlow assignment and GitHub assignment are separate.** Assigning a local work
item does not set the GitHub issue assignee. Set GitHub assignees in the direct GitHub
view. The project issue sync still uses the backend App installation token or configured
server token; direct repository actions use the signed-in person's GitHub token.

### Current scope and remaining parity work

The `/api/v2` GitHub screen now covers the legacy `/api/v1` account linking/login,
repository listing, issue and PR creation, close/reopen, comments, and PR reviews.
It additionally exposes GitHub issue assignees and PR reviewer requests. The native
project sync still imports **issues only**. PRs, commits, CI runs, review history,
GitHub Projects, and all personal history are not imported into native project data.
Direct GitHub actions appear in the GitHub screen; they do not automatically create
native project work items unless the repository is connected and an issue poll or
webhook processes them. The legacy `/api/v1` API remains in the repository for older
development flows, but the active frontend uses `/api/v2` exclusively. Full parity
across every non-GitHub `/api/v1` feature has not been audited or claimed here.

Remaining improvements:

1. Import PRs, commits, CI results, comments, and reviews into native repository and
   project views with pagination, progress, and clear data ownership.
2. Map verified GitHub identities to AcuityFlow members so a local assignment can
   optionally update a GitHub assignee, with visible confirmation on both sides.
3. Add incremental GitHub event coverage for PRs, reviews, installations, and
   repository permission changes; handle token revocation and rate limits in the UI.
4. Add end-to-end tests with a disposable GitHub App installation for Admin, Manager,
   and Employee: link, repeat login, repository access, issue/PR writes, assignees,
   reviewer requests, initial import, conflicts, and disconnect.
5. Review production credential storage and backup policy. Tokens are encrypted in
   PostgreSQL, but the encryption key is an environment secret and rotation/revocation
   operations still need an operational procedure.
