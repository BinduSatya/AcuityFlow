# Using AcuityFlow with your GitHub account

This guide is for a person who is new to AcuityFlow and wants to sign in with GitHub
and work on their GitHub repositories. It also lists what an AcuityFlow Admin and a
GitHub repository owner must do first. It describes the active `/api/v2` flow.

## Short answers

| Question | Answer |
| --- | --- |
| Can a new person sign in with GitHub straight away? | **No.** The first sign-in must use an AcuityFlow email and password. GitHub sign-in works only after the person links GitHub to that account. |
| Can a person create an AcuityFlow account with GitHub? | **No.** There is no self sign-up. An AcuityFlow Admin must send an invitation. |
| Can a person see all of their GitHub repositories? | **Yes, the ones they choose.** AcuityFlow lists repositories where the **AcuityFlow GitHub App is installed** and which the person can access. If the person has no installation yet, **Connect GitHub** takes them straight to GitHub's install page, where they pick **All repositories** or selected ones. Organization repositories need an organization owner's approval once. |
| Can the backend install the App for them? | **No.** GitHub has no API for that. A person must approve the installation on github.com. AcuityFlow only sends them to the right page and brings them back. |
| Does a matching email link the accounts? | **No.** A GitHub account is linked only when the signed-in person approves it. One GitHub account can be linked to only one AcuityFlow user. |

## The whole flow at a glance

```mermaid
sequenceDiagram
    actor Admin
    actor User as New user
    participant AF as AcuityFlow
    participant GH as GitHub

    Admin->>AF: Invite user (People & Projects)
    AF-->>User: Email with one-time invitation token
    User->>AF: Accept invitation: token and new password
    User->>AF: Sign in with email and password
    User->>AF: GitHub page, Connect GitHub
    AF->>GH: Redirect to GitHub App authorization
    User->>GH: Approve
    GH->>AF: Callback with code
    AF->>AF: Save GitHub ID and encrypted tokens
    AF->>GH: Does the user have any App installation?
    alt No installation yet
        AF-->>User: Redirect to github.com/apps/acuityflow/installations/new
        User->>GH: Choose repositories, Install
        GH->>AF: Setup URL (/api/v2/github/setup)
    end
    AF-->>User: GitHub page shows "Connected as <login>"
    AF->>GH: List App installations and their repositories
    AF-->>User: Repository list
    Note over User,AF: Later visits: "Sign in with GitHub"
```

## Before you start

These steps are done once, by different people.

### 1. The AcuityFlow Admin invites the person

1. Sign in to AcuityFlow as an Admin and open **People & Projects**.
2. Invite the person with their email address, employee number, display name and
   role (**Admin**, **Manager** or **Employee**).
3. AcuityFlow emails a one-time invitation token. If email is not set up or fails,
   the Admin sees the token and can send it to the person privately.
4. Add the person to the AcuityFlow projects they need. GitHub repository access does
   not depend on project membership, but project work items do.

### 2. The App owner configures the GitHub App (once)

The App is [AcuityFlow](https://github.com/apps/acuityflow) (`acuityflow`). In
**GitHub → Settings → Developer settings → GitHub Apps → AcuityFlow → General**:

| Setting | Value |
| --- | --- |
| Callback URL | `https://acuity-flow-hdl3.vercel.app/api/v2/auth/github/callback` (add `http://localhost:8000/api/v2/auth/github/callback` for local testing) |
| Expire user authorization tokens | On |
| Request user authorization (OAuth) during installation | **Off**. AcuityFlow does the user authorization itself, with PKCE and a signed state. Turning this on disables the Setup URL. |
| Setup URL | `https://acuity-flow-hdl3.vercel.app/api/v2/github/setup` |
| Redirect on update | On, so users also come back after changing repository access |
| Where can this GitHub App be installed? | **Any account**, so other people can install it on their own accounts and organizations |

The App needs **Issues: Read and write** and **Pull requests: Read and write**. When the
App's permissions change, each installation owner must approve them on GitHub. Ask
only for the permissions AcuityFlow uses: organization owners review the list before
they approve, and a long list makes them less likely to agree.

### 3. The operator configures the backend

These are set on the backend server. A normal user does not need them.

```text
GITHUB_CLIENT_ID=...
GITHUB_CLIENT_SECRET=...
GITHUB_CALLBACK_URL=https://<frontend-host>/api/v2/auth/github/callback
GITHUB_TOKEN_ENCRYPTION_KEY=...   # Fernet key; keep it stable
GITHUB_APP_SLUG=acuityflow        # enables the install step and "Manage repository access"
```

If `GITHUB_APP_SLUG` is empty, everything still works, but users must find the
install page themselves. Database migration `0012_github_users` must be applied. On
EC2, `compose.yaml` passes these variables to the API container. See the
[README](../README.md#github-onboarding-and-work-flow-apiv2) for details.

## Step by step for the new user

### Step 1: Accept the invitation

1. Open the AcuityFlow sign-in page and select **Accept invitation**.
2. Paste the invitation token from the email and choose a password.
3. You see *"Invitation accepted. Sign in with your new password."*

### Step 2: Sign in with email and password

Sign in with your email and the new password. This first sign-in cannot use GitHub.

### Step 3: Connect GitHub (one time)

1. Open **GitHub** in the menu.
2. Under **Your GitHub account**, select **Connect GitHub**.
3. GitHub shows the AcuityFlow App authorization page. Check that you are signed in
   to the correct GitHub account, then select **Authorize**.
4. **If the App is not installed anywhere you can access yet**, GitHub's install
   page opens next. Pick your personal account or an organization, then choose
   **All repositories** or **Only select repositories**, and select **Install**.
   For an organization you don't own, the button is **Request**, and an owner must
   approve it.
5. GitHub sends you back to the AcuityFlow **GitHub** page. It shows
   **Connected as `<your-github-login>`** and your repositories. **My issues** and
   **My pull requests** load automatically once the App has repository access.
   They show items you authored or are assigned to across the repositories
   available to your GitHub App authorization.

AcuityFlow now stores your GitHub user ID and your GitHub tokens. The tokens are
encrypted, and AcuityFlow renews them automatically.

### Step 4: View your repositories

After you connect, the **GitHub** page loads your repositories automatically:

- AcuityFlow asks GitHub for every App installation your account can access.
- For each installation, it lists the repositories you can access.
- The **Repository** drop-down shows each one as `owner/name`. Private repositories
  are included if the App is installed on them and you have access.
- **Work across GitHub repositories** automatically loads recent issues and pull
  requests for every authorized repository. Expand a repository to see both lists,
  or select **Browse issues** or **Browse pull requests** to see its full history.

To add or remove repositories later, select **Manage repository access**. It opens
GitHub's install page. Choose **Configure** next to an account, change the repository
list, and save. GitHub sends you back and the list refreshes. If you have no
repositories, the page shows an **Install on GitHub** button instead.

### Step 5: Work on a repository

Choose a repository, then choose **Issues** or **Pull requests**.

| You can | Notes |
| --- | --- |
| See issues and pull requests | 100 at a time. Select **Load more** to see more. |
| Create an issue | Title, description and optional GitHub assignees (comma-separated logins). |
| Create a pull request | Give an existing **head branch** that has changes and a **base branch**. AcuityFlow does not create or push branches. |
| Close or reopen | Works for issues and pull requests. |
| Comment | Select an item to see its comments and add one. |
| Review a pull request | **APPROVE**, **REQUEST CHANGES** or **COMMENT**. |
| Request reviewers or set assignees | Use GitHub logins, separated by commas. |
| Open on GitHub | The **GitHub** button opens the item on github.com. |

Every action uses **your own** GitHub token. On GitHub, the action appears as done by
you through the AcuityFlow App. GitHub still checks your permissions on the repository.

### Step 6: Sign in with GitHub next time

1. On the sign-in page, select **Sign in with GitHub**.
2. Approve on GitHub if it asks. If you already approved the App, GitHub may go
   straight back to AcuityFlow.
3. You are signed in and taken to the **GitHub** page.

A session lasts up to 8 hours. After that, sign in again with GitHub or your password.
Your password still works.

## Disconnecting

- **In AcuityFlow:** on the **GitHub** page, select **Disconnect**. This deletes the
  stored link and tokens. GitHub sign-in stops working until you connect again.
- **On GitHub:** go to **Settings → Applications → Authorized GitHub Apps** and revoke
  AcuityFlow. This revokes the App's authorization on GitHub's side.

To link a different GitHub account, disconnect first, then connect the new account.

## GitHub repositories and AcuityFlow projects

The **GitHub** page is a direct view of GitHub. Issues you create there **do not**
become AcuityFlow work items automatically.

To import a repository's issues into an AcuityFlow project, an **Admin** connects the
repository in that project's GitHub settings and enables polling. The Admin selects
**Poll GitHub now** for the first import. After that, polling runs every six hours.
Only members of that project see the imported work items. Only issues are imported,
not pull requests or commits.

An AcuityFlow assignment and a GitHub assignee are separate. Assigning a work item in
AcuityFlow does not set its GitHub assignee.

## Troubleshooting

These are the messages AcuityFlow shows, and what to do.

| Message | Cause | Fix |
| --- | --- | --- |
| *Sign in and link GitHub before using GitHub login* | You used **Sign in with GitHub** before linking, or with a different GitHub account. | Sign in with your password and do Step 3. Check which GitHub account your browser is signed in to. |
| *GitHub account is already linked to another user* | That GitHub account is linked to another AcuityFlow user. | That user must disconnect it, or an Admin must help. |
| *Disconnect the existing GitHub account first* | Your AcuityFlow account is linked to another GitHub account. | Select **Disconnect**, then connect again. |
| *No accessible repositories yet…* | The App is not installed on any repository you can access. | Select **Install on GitHub**. |
| *Installation requested. A GitHub organization owner must approve it…* | You requested the App for an organization you don't own. | Ask an organization owner to approve it under the organization's **Settings → GitHub Apps**. Then select **Refresh repositories**. |
| No **Install on GitHub** or **Manage repository access** button | `GITHUB_APP_SLUG` is not set on the backend. | Install from `https://github.com/apps/acuityflow/installations/new`, and ask the operator to set it. |
| *This repository is not available to your GitHub App authorization* | The App was removed from the repository, or you lost access. | Reinstall the App or ask the owner for access. |
| *GitHub authorization expired; reconnect* | The stored GitHub token can no longer be renewed. | Select **Connect GitHub** again. |
| *GitHub authorization was cancelled* | You cancelled on GitHub, or GitHub returned an error. | Try **Connect GitHub** again. |
| *AcuityFlow session changed; sign in and try again* | Your AcuityFlow session changed during the GitHub step. | Sign in again, then connect. |
| *GitHub sign-in is not configured* | The backend has no GitHub App settings. | Ask the operator to set the variables in "Before you start", step 3. |
| *GitHub credentials cannot be decrypted* | The backend encryption key was changed. | Reconnect GitHub. The operator should keep the key stable. |
| *Too many GitHub installations or repositories* | More than 10,000 installations, or more than 10,000 repositories in one installation. | Install the App on selected repositories only. |
| A GitHub action fails with a permission error | You or the App lack permission on that repository. | Ask the repository owner for access, or ask them to approve the App's updated permissions. |

## How it works (technical reference)

| Step | Endpoint | What happens |
| --- | --- | --- |
| Connect | `GET /api/v2/auth/github/start?intent=link` | Requires an AcuityFlow session. Starts GitHub authorization with PKCE (S256) and a signed, short-lived state cookie tied to the current session. |
| Sign in | `GET /api/v2/auth/github/start?intent=login` | No session needed. Starts the same authorization. |
| Callback | `GET /api/v2/auth/github/callback` | Checks the state, exchanges the code, and reads the GitHub user. For `link`, it saves the GitHub ID for the signed-in user. For `login`, it finds an active user already linked to that GitHub ID and issues the `af_session` and `af_csrf` cookies. If none is found, it refuses. Then, if `GITHUB_APP_SLUG` is set and `GET /user/installations` returns none, it redirects to the App's install page instead of the frontend. |
| Setup URL | `GET /api/v2/github/setup` | GitHub's redirect after install or update. Sends the user to the frontend GitHub page with `github_auth=installed`, or `install_requested` for a pending organization request. It trusts no query parameters; repositories are always read with the user's own token. |
| Status | `GET /api/v2/github/status` | Returns `linked`, `authorized`, `login` and `installUrl` (`null` when `GITHUB_APP_SLUG` is not set). |
| Repositories | `GET /api/v2/github/repositories` | Calls `GET /user/installations`, then `GET /user/installations/{id}/repositories` for each one, with the user's token. |
| Repository work | `GET /api/v2/github/repository-work?repository_id=ID` | Returns recent issues and pull requests for up to four requested repositories after checking that each is available to the connected user. |
| My work | `GET /api/v2/github/my-work/{kind}?page=N` | Searches GitHub for issues or pull requests authored by or assigned to the connected user and shows results from their App repositories. |
| Items | `GET /api/v2/github/repositories/{id}/{issues\|pulls}?page=N` | 100 per page, all states. |
| Disconnect | `DELETE /api/v2/github/authorization` | Deletes the row in `integration.github_users`. |

Tokens are stored encrypted (Fernet) in `integration.github_users` and renewed with the
refresh token when they expire. The code is in
[relational_github_user.py](../backend/app/relational_github_user.py),
[github_auth_service.py](../backend/app/github_auth_service.py) and
[github_user_service.py](../backend/app/github_user_service.py). The UI is in
[NativeGitHubAccount.tsx](../frontend/src/app/NativeGitHubAccount.tsx).
