# GitHub sign-in for AcuityFlow

This flow uses GitHub App user authorization. It is independent of GitHub App installation
tokens, issue sync, and webhooks.

## GitHub App and deployment settings

1. In the GitHub App's General settings, register
   `https://acuity-flow-hdl3.vercel.app/api/v1/auth/github/callback` as a callback URL.
2. Copy the Client ID and generate a client secret.
3. Add `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, and
   `GITHUB_CALLBACK_URL=https://acuity-flow-hdl3.vercel.app/api/v1/auth/github/callback`
   to the **backend Vercel project's** environment settings. Redeploy the backend and
   frontend. The local `backend/.env` is not uploaded to Vercel.
4. Keep the existing frontend `/api/v1` rewrite to the backend. Its same-origin path
   makes the AcuityFlow session cookies available to the frontend.
5. Configure the backend's shared S3 state as described in [backend setup](../backend/README.md).
   User accounts, GitHub links and authentication versions must remain available
   across Vercel function instances. Also set the shared backend
   `SESSION_SIGNING_SECRET`; see [browser authentication](authentication.md).

For local testing, also register
`http://localhost:8000/api/v1/auth/github/callback` in the GitHub App and set
`GITHUB_CALLBACK_URL` to that value in `backend/.env`. Run the frontend on port 5173
and backend on port 8000. Use the deployed callback value in Vercel.

## User flow

An existing AcuityFlow user signs in with a password or accepts an invitation and then
clicks **Link GitHub** in the workspace header. After GitHub authorization, AcuityFlow
stores their stable GitHub user ID against their local account. They can then sign out
and use **Continue with GitHub** on the sign-in page. Unlinked GitHub accounts cannot
enter the workspace; a matching GitHub email does not grant an AcuityFlow membership.

The start route uses one-time state and PKCE values in a signed, short-lived HttpOnly
cookie. The callback exchanges the code on the backend, reads GitHub's `/user` endpoint,
discards the temporary GitHub user token, and issues the ordinary AcuityFlow session.
Inactive local accounts or memberships cannot sign in through GitHub.

The App ID and private key are used for installation authentication, not for user
sign-in. The existing repository issue integration still uses `GITHUB_TOKEN`; using
GitHub App installation tokens for issue sync requires a separate implementation.
