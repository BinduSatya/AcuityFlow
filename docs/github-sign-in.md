# Legacy GitHub App access (`/api/v1`)

The active frontend uses `/api/v2`. Its current GitHub connection, login, issue and
PR flow is documented in the [root README](../README.md#github-onboarding-and-work-flow-apiv2).
The details below apply only to the older JSON/S3 `/api/v1` implementation. The
legacy frontend GitHub screen has been removed from the active source tree.

The GitHub App authorization links an existing AcuityFlow account to GitHub. Each
AcuityFlow request uses the signed `af_session` cookie. The backend stores each person's
GitHub access and refresh tokens encrypted in shared state. GitHub checks that person's
permissions, the App's permissions, and its installation on every repository call.

## GitHub settings

1. In the App's **Permissions & events**, set **Issues: Read and write** and **Pull
   requests: Read and write**. Add **Contents: Read** to inspect files/branches. Add
   **Contents: Read and write** only if AcuityFlow will write commits. Approve updated
   permissions on existing installations.
2. Install the App on each personal account or organization whose repositories should
   appear. An organization owner may need to approve it. Choose all or selected repos.
3. Set callback URL to
   `https://acuity-flow-hdl3.vercel.app/api/v1/auth/github/callback`. The frontend's
   `/api/v1` rewrite forwards it to the backend with same-origin cookies. For local
   testing, add `http://localhost:8000/api/v1/auth/github/callback` separately.
4. Set webhook URL to
   `https://acuity-flow-rouge.vercel.app/api/v1/github/webhook`, generate a secret,
   and subscribe to **Issues**, **Issue comment**, **Pull request**, **Pull request
   review**, **Pull request review comment**, **Installation**, and **Installation
   repositories**. The shared endpoint verifies the signature and mirrors issue
   events for connected repositories. Other events are acknowledged but not yet
   mirrored into AcuityFlow project data.

## Backend environment

Set these on the **backend Vercel project** and redeploy. A local `backend/.env` is not
uploaded to Vercel.

```text
GITHUB_CLIENT_ID=YOUR_APP_CLIENT_ID
GITHUB_CLIENT_SECRET=YOUR_APP_CLIENT_SECRET
GITHUB_CALLBACK_URL=https://acuity-flow-hdl3.vercel.app/api/v1/auth/github/callback
GITHUB_WEBHOOK_SECRET=YOUR_RANDOM_WEBHOOK_SECRET
GITHUB_TOKEN_ENCRYPTION_KEY=YOUR_FERNET_KEY
```

Generate a Fernet key once:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Keep it stable and secret. Losing it makes stored GitHub credentials unreadable, so
users must reconnect. The backend also needs shared S3 state and
`SESSION_SIGNING_SECRET` as in [backend setup](../backend/README.md). Never put these
secrets in frontend variables.

The App ID, private key, and installation access token are not required for these
user-triggered actions. The optional legacy `GITHUB_TOKEN` path remains for older
connections. New connections created by an authorized user use that person's token.
Background App-only automation would require installation credentials.

## User flow

1. Sign in with an AcuityFlow password, then click **Link GitHub**. The user authorizes
   the App. An unlinked GitHub account cannot sign in merely because its email matches.
2. Open **GitHub**. This screen lists repositories in App installations available to
   the user. If empty, install the App or ask the organization owner to approve it.
3. Create, close/reopen, and comment on issues; create, close/reopen, comment on, and
   review PRs. A PR needs an existing head branch with changes and a base branch.
4. A project manager can connect a listed repository to a GitHub project. The normal
   **Tickets** page then creates GitHub issues as the acting user. Local ticket updates
   and sync also use a delegated token for these connections.

GitHub may reject an action if the App or person lacks permission, or the installation
is removed. `DELETE /api/v1/github/authorization` removes the local stored credentials;
to revoke at GitHub too, use GitHub account settings.

The repository still uses a JSON/S3 development state store. Tokens are encrypted in
it, but this backend is not a production credential vault. Before a public rollout,
migrate credentials and project state to a maintained database and secret store, and
add operational handling for token rotation, revocation, rate limits, and webhook
retries.
