# AcuityFlow browser authentication

Password and GitHub App sign-in issue the same AcuityFlow credentials. The browser sends
them as cookies on later `/api/v1` requests; it does not send a password or GitHub token
with each request.

## Signed session cookie

`af_session` is a fixed-format, HMAC-SHA256 signed token in an HttpOnly, SameSite=Lax
cookie. On HTTPS deployments it is also Secure. It contains the selected user,
employee, organisation and membership IDs, role, email, display name, authentication
version, CSRF digest, issue time and expiry. The contents are encoded, **not encrypted**;
do not add secrets or private data to the claims. The signature prevents a browser from
changing a role or other claim. The backend requires the same `SESSION_SIGNING_SECRET`
on every instance. Set a random value of at least 32 characters in the backend
environment; never use a frontend variable or commit it to Git.

The backend does not create or look up an `auth_sessions` row. On every protected
request it verifies the token signature and expiry, then checks the current user,
employee and membership in the application data store. A changed role, inactive
membership, changed identity, or mismatched per-user `auth_version` makes the token
invalid. Project and ticket access checks then run for the selected membership. This
uses no server-side **session** state, while still consulting current application data
for authorization and immediate revocation.

The default expiry is `SESSION_TTL_MINUTES=480` (eight hours); accepted values are 1
through 480. The browser cookies have the same maximum age. An expired token requires
another password or GitHub sign-in. Changing `SESSION_SIGNING_SECRET` invalidates every
existing token. Existing opaque `af_session` cookies from the previous implementation
also require a fresh sign-in after deployment.

## CSRF and invalidation

`af_csrf` is a separate readable SameSite=Lax cookie. For POST, PATCH, PUT and DELETE,
the frontend copies it into `X-CSRF-Token`. The backend checks the header against the
cookie and its digest in the signed session token. It also rejects an unexpected
Origin header. The session token itself is never exposed to JavaScript.

Logout increments the user's `auth_version`, so it signs the user out on **all devices**.
Password reset and organisation switch also increment this version. The new
organisation token carries the selected membership; an old token cannot be replayed.
No per-session revocation list is required. The legacy `auth_sessions` table remains
in the JSON format for compatibility but receives no new rows.

## Credential email

The legacy signup API emails a verification token when `GOOGLE_APP_PASSWORD` is set.
The public password reset endpoint sends a reset token to the account address. Its
response is the same for known and unknown accounts. The credential emails explain
which legacy endpoint accepts each token.

Native invitations and administrator-issued password resets link to the AcuityFlow
sign-in form. Recipients copy the one-time token from the email into the form.
The administrator can share the token privately if email delivery fails or is disabled.

## Deployment

Set `SESSION_SIGNING_SECRET` to a stable random value in the **backend Vercel project**
and redeploy. The local `backend/.env` value is only for local development. Keep the
frontend `/api/v1` rewrite so cookies are first-party. The shared S3 JSON state is
still needed for user accounts, GitHub account links, membership and role changes,
and `auth_version` updates across backend instances.
