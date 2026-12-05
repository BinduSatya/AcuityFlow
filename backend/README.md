# AcuityFlow backend prototype

> **Current status (4 December 2026):** The backend and live workspace support local signup/verification, atomic bulk invitations, password reset, organisation switching, manual project and sprint planning/reopening, ticket assignments/comments/dependencies, explicit remaining effort, leave cancellation, versioned capacity and burndown snapshots, local scheduled check-in/report jobs, deterministic scoped chat with confirmed manual ticket actions, evidence, retrospectives, review template/cycle creation, reviewer exception resolution, scoring, approval/publication, submitted form returns, versioned result corrections, private individual/cycle PDF/DOCX/XLSX exports and image attachments, expired credential/export cleanup, and GitHub issue sync, signed webhooks and optional verified issue writes. Run `python -m pytest -q`, `python -m ruff check .`, and `python -m ruff format --check .` in `backend`; run `npm.cmd test` and `npm.cmd run build` in `frontend`. The full requested backend remains incomplete; see `docs/backend-progress.md`. The local demo returns development tokens when Google Workspace email is disabled.

The demo reads the immutable supplied seed on first startup. A local launch writes a separate JSON runtime file. Docker Compose uses PostgreSQL. Simulated writes enter an outbox and become visible after an authorised manager runs local sync. The GitHub adapter contacts GitHub when explicitly configured and invoked.

## Docker deployment

Run the following from the repository root. Use distinct generated values and a demo password of at least 12 characters.

```sh
cp .env.example .env
# Edit .env before starting the services.
docker compose up --build -d --wait
curl -fsS http://localhost:8000/ready
docker compose ps -a
```

The API, scheduler, and migration services use the `acuityflow-backend:local` image. Change the image tag with `ACUITY_BACKEND_IMAGE`. Compose waits for PostgreSQL before running `alembic upgrade head` under the migration login. The migration service checks that the database is at the release head before it exits. The API starts after migration succeeds, and the leased worker starts after the API is ready. The EC2 deployment script explicitly runs the new image?s migration command before it updates the API and worker containers. PostgreSQL stays on the Compose network. Nginx on the host can proxy to the API's loopback port. For a hosted demo, configure HTTPS, set `COOKIE_SECURE=true`, set `FRONTEND_ORIGIN` to the exact frontend origin, and point the frontend's same-origin Vercel rewrite at the Nginx endpoint.

On a fresh data volume, PostgreSQL initializes the three extensions and separate login roles for migrations, the API, and the worker. Changes to the password variables after initialization require a corresponding database password rotation. The `postgres` volume holds the database. The `files` volume holds legacy local attachments and exports. `docker compose down` preserves both. A separate Compose project and `ACUITY_API_PORT` give you a fresh demo without touching an existing stack.

### Native API and hosted deployment

The PostgreSQL API exposes native identity, RBAC, projects, handovers, tickets, sprints, work entries, evidence, reviews, and notifications under `/api/v2`. Use `/docs` on the API host for the route contract. The frontend uses this native API and its independently bootstrapped accounts. For a native-only deployment, set `LEGACY_API_ENABLED=false`, `APP_ENV=production`, and `COOKIE_SECURE=true`. Terminate HTTPS on the host reverse proxy and set `FRONTEND_ORIGIN` to the exact origin of a native API client.

**Workspace → Chat** answers questions about your accessible projects and performance reviews. Try “Give me an overview of all projects”, “Which tickets are blocked?”, “Show my monthly reviews”, or “Summarize reviews for Q4 2026”. Quarterly summaries use monthly review records whose periods end in the requested calendar quarter. Ticket and sprint questions use the selected project. Replies use live PostgreSQL records and link to their sources. Set `CHATBOT_BEDROCK_MODEL_ID` with the backend's AWS region and credentials or IAM role to enable Bedrock interpretation of more phrasings and summaries of ticket and sprint results.

Create the first native Admin on a fresh database from the deployment host. The command prompts for the password and records the operator in the audit history.

```sh
docker compose run --rm --no-deps migrate python -m scripts.bootstrap_admin \
  --email admin@example.com --employee-no ADMIN-001 \
  --name "Company Admin" --operator "Deploy operator"
```

Each native account belongs to one organisation. To provision another organisation
in the same database, run the same bootstrap command with a new email, employee
number, and `--organisation-slug` / `--organisation-name`. Bootstrap copies the
system roles and permission grants into that organisation. Email addresses remain
unique across the database; cross-organisation membership for one account is not
supported yet. Core identity, project, role and review records have database
organisation keys and cross-organisation foreign-key checks. Other project-owned
records rely on scoped API queries through their project or user; row-level
security is not enabled, so this is not yet full AF-068 tenant isolation.

### Google Workspace email

Set `GOOGLE_APP_PASSWORD` in the deployment environment to enable Gmail SMTP over STARTTLS on port 587. The default `GOOGLE_MAIL_SENDER` is `rishendra.tiruveedhula@bizacuity.com`. If you override it, use the Google Workspace mailbox that issued the app password. Google requires 2-Step Verification and must allow app passwords for the account. Keep the secret in the environment or a deployment secret store. [Google App Passwords](https://support.google.com/accounts/answer/185833)

Docker Compose passes these settings to both the API and the worker. Set `FRONTEND_ORIGIN` to the public AcuityFlow URL so recipients can open the email links. Start the worker and apply all migrations before enabling mail. Leave `GOOGLE_APP_PASSWORD` empty for local mode without SMTP.

- The API sends invitation, verification and password reset emails for the corresponding identity flows. Native invitation and reset emails open the matching sign-in form. Legacy verification and reset emails describe the API workflow.
- The worker sends check-in reminders, recipient-scoped daily reports, and separate incomplete-ticket lists for assignees. Native projects with an enabled check-in policy are eligible for daily reports at 19:00 project-local time.
- The worker sends review assignments and publication notices. Ticket assignments, sprint deadline reminders and pending manager feedback use email when Google Chat is unavailable or delivery fails.
- Native notification emails use the PostgreSQL job queue for deduplication, retries and failed-delivery state. A timeout after Gmail accepts an email can still result in a duplicate on retry.

### Google Chat notifications

Use the public HTTPS hostname that routes to the FastAPI service. In Google Cloud Console under Google Chat API → Configuration → Triggers, select **Use a common HTTP endpoint URL for all triggers** and enter:

```text
https://<public-backend-host>/api/v2/integrations/google-chat/events
```

1. Set `GOOGLE_CHAT_ENDPOINT_URL` on the API to that exact URL. Save the Google Chat configuration and copy the service account email shown in **Connection settings** to `GOOGLE_CHAT_INVOKER_EMAIL`. This endpoint handles Google Workspace add-on Chat events and verifies a Google ID token with that URL as its audience. [Verify requests from Google Chat](https://developers.google.com/workspace/chat/verify-requests-from-chat)
2. Create a service account for outbound Chat API calls in the same Google Cloud project as the Chat app. Inject its JSON key as `GOOGLE_CHAT_SERVICE_ACCOUNT_JSON` into the worker through your deployment secrets. The worker uses the `chat.bot` scope. [Authenticate as a Google Chat app](https://developers.google.com/workspace/chat/authenticate-authorize-chat-app)
3. Give recipients access to the Chat app. Each recipient opens a DM with it and sends a message. The app replies with their numeric Google Chat user ID. Set `GOOGLE_CHAT_USERS` on the worker to a JSON object mapping each employee or manager's AcuityFlow account email to their verified Google Chat ID, for example `{"employee@example.com":"123456789","manager@example.com":"987654321"}`. Workspace-wide installation can also provision the DM, and administrators can look up IDs in the Workspace Directory. Recreate the API and worker containers after changing the mapping so both pick up the new environment. [Find a direct message space](https://developers.google.com/workspace/chat/find-direct-message-in-spaces)
4. Apply migrations with `alembic upgrade head` and run the standalone `python -m app.worker` process alongside the API. Docker Compose runs both steps and reads the Google Chat settings from the root environment. Set `FRONTEND_ORIGIN` to the app URL so notification links open the workspace. When deploying the API and worker separately, give both processes the same `GOOGLE_CHAT_USERS` mapping.

Mapped employees can ask **“What are my current tickets?”** or **“my tickets”** in a direct message. AcuityFlow returns up to ten of their open assignments, ordered by due date, with status and a link to each ticket.

For flexible phrasing, set `GOOGLE_CHAT_BEDROCK_MODEL_ID` in the root Compose `.env` to a Bedrock model ID or inference profile that supports Converse with system prompts. Set `GOOGLE_CHAT_BEDROCK_REGION` to its AWS Region. Use `AWS_BEARER_TOKEN_BEDROCK` for a Bedrock API key, or use the existing AWS credential variables or an IAM role with `bedrock:InvokeModel`. For direct launches without Compose, export the bearer token in the API process environment. Recreate the API container after changing the model or credentials. [Bedrock Converse](https://docs.aws.amazon.com/bedrock/latest/userguide/conversation-inference.html) · [Bedrock API keys](https://docs.aws.amazon.com/bedrock/latest/userguide/api-keys-use.html)

Bedrock interprets free-form questions from mapped users in direct messages. AcuityFlow validates the lookups, checks PostgreSQL access, and supplies the model with the matching records needed to compose a reply. Reviews include status and deadlines. Private review text and scores are excluded. PR lookups use synced records when available or use the sender's linked GitHub authorization for a read-only lookup in an accessible project repository. Include a project or repository when more than one matches. Standard questions remain available when Bedrock is disabled or unavailable.

The worker sends one DM per new ticket assignment. It also reminds the current assignees of unfinished tickets in an active sprint within `GOOGLE_CHAT_SPRINT_DAYS` calendar days of the end date, or earlier if a ticket's planned due date exceeds the sprint end. It uses the project's time zone. During the final `GOOGLE_CHAT_REVIEW_HOURS` before an active review cycle deadline, it reminds each assigned manager whose feedback is still pending. The defaults are 2 days and 48 hours. The worker retries delivery failures and records successful sends in PostgreSQL. To smoke-test delivery, assign an open ticket to a mapped employee and check their DM after the next worker run.

Log in at `POST /api/v2/auth/login`. On native writes, send the `af_native_csrf` cookie value in `X-CSRF-Token`. An Admin creates a department, invites a Manager, assigns the Manager to the department, and creates a project with that Manager as the initial responsible person. The invitation response contains the one-time token for the operator to share privately. Restricted routes recheck the current role grant, capability, and resource scope.

Create a project check-in policy through `PUT /api/v2/projects/{project_id}/checkin-policy`. Use `{"revision":0,"enabled":true,"local_time":"18:00"}` for its first revision. The worker creates deduplicated in-app reminders after the project-local cutoff. Members can read and mark their own notifications through `/api/v2/notifications`.

The scoped sprint dashboard at `/api/v2/sprints/{sprint_id}/dashboard/{view}` provides overview, burndown, ticket, capacity, category, and reviewer views.

### S3 and GitHub configuration

Set `S3_ENABLED=true` along with `S3_BUCKET` and `AWS_REGION`. The backend also accepts `S3_STATE_BUCKET` and `S3_REGION` from an existing environment file. The legacy state-object key is unused. The AWS SDK uses the EC2 instance profile by default and accepts environment credentials for local verification. Set `S3_KMS_KEY_ID` to use a specific customer-managed key. Use a private bucket with public access blocked and versioning enabled.

If the AWS variables are in `backend/.env` and the database passwords are in the root `.env`, run:

```sh
S3_ENABLED=true docker compose --env-file backend/.env --env-file .env up --build -d --wait
```

Authorized review images and generated files use private S3 objects with recorded checksums and version IDs. Downloads require API permission for the exact submission or publication. The API decodes and re-encodes permitted image uploads. The legacy API retains local filesystem access when S3 is disabled. Native file routes require S3.

To accept native GitHub issue webhooks, set a dedicated `GITHUB_WEBHOOK_SECRET`, connect a repository to a project via `POST /api/v2/integrations/github/connections`, then configure the GitHub issues webhook at the returned connection's `/webhook` path. Signed payloads are archived before acknowledgment. The worker applies current provider revisions and records conflicts for a scoped Admin decision. Set `GITHUB_TOKEN` for GitHub API polling and outbound writes. Use a repository-scoped token with Issues read permission for polling and Issues write permission for outbound sync. Creating a GitHub issue requires a token that identifies its GitHub user so the worker can verify the author when reconciling an uncertain response. GitHub OAuth application credentials serve a different purpose. Set the token in the backend environment for both the API and worker.

For native per-user GitHub connection and login, configure the GitHub App's user authorization with `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_TOKEN_ENCRYPTION_KEY`, and `GITHUB_CALLBACK_URL=https://YOUR_FRONTEND_ORIGIN/api/v2/auth/github/callback` on the API. Register that exact callback in the GitHub App. Optionally set `GITHUB_APP_SLUG` and the App's Setup URL (`https://YOUR_FRONTEND_ORIGIN/api/v2/github/setup`) so users without an installation go straight to GitHub's install page; see [docs/github-user-onboarding.md](../docs/github-user-onboarding.md). Migration `0012_github_users` creates the encrypted native credential table. Admins, Managers, and Employees can connect from the native GitHub page after accepting an AcuityFlow invitation, then use GitHub login on later visits. Direct issue and PR actions use each user's GitHub token; project polling and outbound work-item sync use the backend App installation token or `GITHUB_TOKEN`. See the [native user flow](../README.md#github-onboarding-and-work-flow-apiv2).

Enable polling on the connection to run the initial import and incremental reconciliation every six hours. An Admin can also queue a run with `POST /api/v2/integrations/github/connections/{connection_id}/sync`. Use `{"full":true}` for a full scan. Inspect the run at `GET /api/v2/integrations/github/connections/{connection_id}/sync/{run_id}`. Archived responses use the configured private bucket.

Enable writes on the connection separately. To publish a native issue or push changes to a linked issue, use `POST /api/v2/integrations/github/connections/{connection_id}/work-items/{item_id}/sync` with the current work item `version`. The worker checks current authorization and compares GitHub and local values against the last agreed version. Use the returned job ID to inspect status at `GET /api/v2/integrations/github/connections/{connection_id}/outbound/{job_id}`. A normal local save updates AcuityFlow. An explicit sync submits a GitHub job.

### Populate the native demo

The current frontend uses `/api/v2` and PostgreSQL. The commands below populate the **local Compose database only**. The hosted Vercel frontend uses its separately configured backend, which must be seeded on its host with the migration login. To populate a disposable development database with two projects, two offline repository records, and ten accounts, start Compose and run the native seed using the migration login:

```powershell
docker compose up --build -d --wait
docker compose run --rm --no-deps migrate python -m scripts.seed_native_demo --apply
docker compose run --rm --no-deps migrate python -m scripts.seed_native_demo
```

The first command with `--apply` prompts for one shared demo password (at least 12 characters). You can instead pass it through `DEMO_PASSWORD` in the container environment. The password is never stored in the seed file or printed by the command. For the current local walkthrough, the shared password is `AcuityFlowDemo!2026`. See [the native demo accounts](../docs/native-demo.md) for all ten emails. The three roles are one Admin, two Managers, and seven Employees.

Nova Commerce has Priya and four Employees; Atlas Operations has Daniel and three Employees. Each has an active and a completed sprint, nine varied tickets, work entries, evidence, reviews, notifications, and an offline repository. The repository records are sample data only: polling and outbound writes are disabled, and the seed has no GitHub credential or live webhook data. This does not populate the separate legacy `/api/v1` JSON runtime.

### Populate the sprint burndown sample

`scripts.seed_sprint_sample` loads the "Burndown and Retro Sample" spreadsheet as project **GAMWIT** (`GAMWIT-SAMPLE`). It creates eleven team members plus one Admin, with emails `<name>.sprint-sample@example.test` (for example `karthik.`, `renu.` or `sprint_admin.`). It also creates three sprints:

- MS 225 is closed and holds the spreadsheet's 44 tickets, bandwidth, leave, header days and retrospective.
- MS 226 is active and half-way through.
- MS 227 is planned, so its header can still be edited.

Ticket effort comes only from offline GitHub issue titles in the `ST mm/dd HRS burned/est (Name)` format. Run it after `alembic upgrade head` with the migration login:

```bash
docker compose run --rm --no-deps -e SPRINT_SAMPLE_PASSWORD='<12+ characters>' migrate python -m scripts.seed_sprint_sample --apply
```

Without the variable it prompts for the password. A second run changes nothing; without `--apply` it only prints counts.

The command inserts all rows in one transaction. A marker makes a second `--apply` leave subsequent demo edits intact. If the demo account prefix or project codes already exist without the marker, the command stops instead of merging with them. The read-only command prints the current demo counts. Use this only with a database where adding demo users and projects is appropriate.

### Schema and verification

Alembic installs the documented 40 business tables across `people`, `work`, `integration`, `review`, `intelligence`, and `ops`. The migration login runs separately from the API and worker logins. The legacy API uses its compatibility table, while the native API writes the relational tables. The worker leases durable rows in `ops.jobs` and fences updates using the lease token.

```sh
docker compose run --rm --no-deps migrate alembic heads
docker compose run --rm --no-deps migrate alembic current --check-heads
docker compose exec -T db psql -U acuity_admin -d acuityflow -c \
  "SELECT table_schema, count(*) FROM information_schema.tables
   WHERE table_type = 'BASE TABLE' AND table_schema IN
     ('people', 'work', 'integration', 'review', 'intelligence', 'ops')
   GROUP BY table_schema ORDER BY table_schema;"
```

The release head is `0016_sprint_operations`, which follows the merge at
`0015_merge_ticket_delivery`. Databases at either former branch head or both
can use the ordinary upgrade. Alembic applies any missing branch before the
sprint migration.

Before deploying this merge to an existing database, take a restorable backup.
Use the same Compose project and data volume. On EC2, use the environment-file
arguments from `backend/deploy/deploy-ec2.sh`. Check migration logs for the
underlying error if deployment fails. Alembic stamping changes version tracking
only, so use the upgrade command to apply pending schema changes.

Integration tests can use a disposable PostgreSQL database via `ACUITY_TEST_JOB_DATABASE_URL` or a running, disposable native API via `ACF_NATIVE_TEST_URL`, `ACF_NATIVE_TEST_EMAIL`, and `ACF_NATIVE_TEST_PASSWORD`. Set `ACF_NATIVE_TEST_S3=true` only for a dedicated test bucket or a test you will clean up. AWS resources require separate lifecycle, backup restore, malware scanning, and access-policy sign-off before production. GitHub sync covers issues. Jira and Azure DevOps parity, PR and commit import, and Bedrock-backed retrieval remain separate release work.

## Shared JSON state for the Vercel demo

Vercel functions have separate, temporary `/tmp` files. AcuityFlow now uses signed, stateless session cookies, but user accounts, roles, GitHub links and token revocation versions still need shared application data. Set `S3_STATE_BUCKET` on the **backend** Vercel project. The backend then reads and writes one private S3 JSON object instead of using `RUNTIME_FILE`. Local development still uses the local JSON file when `S3_STATE_BUCKET` is empty. See [browser authentication](../docs/authentication.md).

For local use of the private S3 state, set `S3_PROFILE` in the gitignored `backend/.env` to a working AWS CLI profile. The repository's test suite clears `S3_STATE_BUCKET` so tests continue to use isolated local JSON files. Vercel cannot read your laptop's AWS profile; set `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` as backend Vercel environment variables instead, and leave `S3_PROFILE` unset there. Never add AWS keys to either `.env` file or to frontend variables.

1. Create a private, general-purpose S3 bucket in an enabled AWS Region. For the current AcuityFlow deployment, use **ap-southeast-2** (Sydney): the AWS account has not opted in to ap-south-2. Keep Block Public Access on and enable bucket versioning for recovery. Choose a unique bucket name.
   After first enabling versioning, AWS recommends waiting 15 minutes before new writes while the change propagates.
2. Create an IAM user or role limited to that bucket and JSON object. For a Vercel deployment using an IAM access key, attach a policy like this, replacing `YOUR_BUCKET_NAME`:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": "s3:ListBucket",
         "Resource": "arn:aws:s3:::YOUR_BUCKET_NAME"
       },
       {
         "Effect": "Allow",
         "Action": ["s3:GetObject", "s3:PutObject"],
         "Resource": "arn:aws:s3:::YOUR_BUCKET_NAME/acuityflow/state.json"
       }
     ]
   }
   ```

3. If you want the existing local runtime data in S3, upload it **before** enabling S3 on Vercel. From `backend`, with a valid AWS CLI profile, run:

   ```powershell
   python -m scripts.upload_state_s3 --bucket YOUR_BUCKET_NAME --region ap-southeast-2 --profile YOUR_PROFILE
   ```

   This validates `data/runtime/state.json`, writes `acuityflow/state.json` only if that object does not exist, and verifies the uploaded bytes. It refuses to overwrite an existing object. The profile must have the IAM permissions above.

4. Add these environment variables to the **backend** Vercel project, then redeploy it:

   ```text
   S3_STATE_BUCKET=YOUR_BUCKET_NAME
   S3_STATE_KEY=acuityflow/state.json
   S3_REGION=ap-southeast-2
   AWS_ACCESS_KEY_ID=YOUR_IAM_ACCESS_KEY_ID
   AWS_SECRET_ACCESS_KEY=YOUR_IAM_SECRET_ACCESS_KEY
   FRONTEND_ORIGIN=https://acuity-flow-hdl3.vercel.app
   SESSION_SIGNING_SECRET=YOUR_STABLE_RANDOM_SECRET_OF_AT_LEAST_32_CHARACTERS
   EXPORTS_DIR=/tmp/acuityflow/exports
   ATTACHMENTS_DIR=/tmp/acuityflow/attachments
   SCHEDULER_ENABLED=false
   ```

   Keep the AWS keys only in Vercel's backend environment settings. The frontend needs no AWS values. On the first start, the backend creates the JSON object from the seed if it does not exist. Changes held only in a previous Vercel `/tmp` file are not imported.

5. Redeploy the frontend if needed, clear old `af_session` and `af_csrf` cookies, and sign in again. Existing opaque session cookies cannot be used after the signed-token change. In browser DevTools, check that `/api/v1/projects`, `/api/v1/checkins`, `/api/v1/dashboard`, and `/api/v1/integrations` all use the frontend domain and respond without intermittent `401` errors.

S3 conditional writes prevent one request from silently overwriting another. A simultaneous write can return `409 State changed; retry the request`; retry that action. Generated export files and uploaded attachment bytes still use temporary local storage and need separate durable storage for reliable downloads. This remains a development demo rather than a production deployment.

## Start the backend on Windows PowerShell

Open PowerShell in the repository root and run:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

The `.` at the end of `pip install --no-deps -e .` means “install this backend directory in editable mode.” Omitting it produces `-e option requires 1 argument`. Run the commands from `backend`; if the prompt already starts with `(.venv)`, activation is already done. Keep this terminal open while using the app. Stop the server with `Ctrl+C`.

Open <http://127.0.0.1:8000/health> to check that it returns `{"status":"ok", ...}`. Interactive API docs are at <http://127.0.0.1:8000/docs>. The frontend expects the API on port 8000.

The default eight-account walkthrough uses `data/seed/acuityflow_demo_8_users.json` and the shared development password `AcuityFlowDemo!2026`. No `.env` file is required. To use another password, set `DEMO_PASSWORD` before the first start. The seed has no usable password hashes; bootstrap writes salted scrypt hashes to the runtime only. Copy `.env.example` to `.env` only if you need to change local settings. On first start, the server creates the runtime state automatically; these preparation commands are optional:

```powershell
python -m scripts.validate_seed
python -m scripts.bootstrap
python -m scripts.export_openapi
```

### Repair the virtual environment from the PowerShell error

The first traceback loaded packages from another project's `AcuityFlow\backend\.venv`. After switching to `python -m uvicorn`, the packages came from this project, but the reported `.venv` still used Python 3.14 with a Python 3.12 `pydantic_core` binary. That mismatch causes `ImportError: cannot import name 'ArgsKwargs'`. Re-running `pip install -r requirements.lock` in the mixed environment can say “Requirement already satisfied” without replacing the incompatible binary. Recreate `.venv` from scratch in `backend`:

```powershell
# Stop the server first. Run from the backend directory.
deactivate
Resolve-Path .venv    # Confirm this is backend\.venv before removing it.
Remove-Item -LiteralPath .venv -Recurse -Force
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Use `python -m uvicorn` so Uvicorn runs with the active environment's Python. If `deactivate` is not recognized, open a new PowerShell terminal in `backend` and continue with `Resolve-Path .venv`.

The standalone JSON server exposes the legacy API. Start the PostgreSQL deployment for the native frontend.

## Optional GitHub issue import and local scheduler

For GitHub App user sign-in, see [GitHub sign-in setup](../docs/github-sign-in.md).

For new GitHub App connections, follow [GitHub App setup](../docs/github-sign-in.md): configure user authorization, encrypted delegated credentials, App permissions and installation, and the shared `/api/v1/github/webhook` URL. The GitHub workspace shows accessible repositories and supports issues, PRs, comments, and reviews. A project manager can connect a repository to a GitHub project; the normal Tickets flow then uses the acting user's token for issue writes and sync. The older shared-token route still accepts `GITHUB_TOKEN` and per-connection identity proof for existing demos; see [provider capabilities](../docs/provider-capabilities.md). The default simulated fixture still works without GitHub credentials.

Set `CLOCK_MODE=realtime` and `SCHEDULER_ENABLED=true` to run the single-process local scheduler every `SCHEDULER_INTERVAL_SECONDS` (default 60). It runs due check-ins/reports on project workdays, captures active sprint snapshots, and cleans up expired tokens and one-hour export files. The default fixed demo clock is intended for repeatable tests and walkthroughs. An Admin can trigger the same jobs with `POST /api/v1/jobs/run-due` and cleanup with `POST /api/v1/retention/run-now`. Keep one backend writer process.

The active demo seed has eight accounts: Alex (`admin@example.test`, Admin), Priya (`priya@example.test`, Manager of Nova Demo), Daniel (`daniel@example.test`, Manager of Internal Operations), and five Contributors: Mira, Leo, Sam, Taylor and Jordan. See [legacy demo accounts](../docs/frontend-demo.md) for the walkthrough. Every contributor belongs to both projects. The password is never copied into the seed. If a runtime file exists from an earlier run, it retains the old accounts and password hashes until explicitly reset.

## Verify

```powershell
python -m pytest -q
ruff check .
```

Runtime data under `data/runtime` is gitignored. To reset, stop the server and run `python -m scripts.reset_demo --confirm RESET_DEMO`. The script backs up `state.json`, then bootstraps a fresh runtime from the immutable seed. This discards local demo mutations in active state; generated attachments and exports remain on disk for manual review and cleanup.

See [backend progress](../docs/backend-progress.md) for implemented and missing requirements. The default fixture runs locally. A write-enabled GitHub connection can create and update sandbox issues using verified employee permissions. AI runs locally. Google Workspace email and Google Chat delivery depend on deployment configuration.



### Active sprint progress

The Sprints page has one block per active sprint. Admins see every project, managers the
projects they manage, and employees the projects they work in. Employees see every ticket in
the consolidated list, but effort, member summaries, progress and attention flags only for
their own tickets. Tickets are flagged when blocked, past their due date or the sprint end,
burned beyond their estimate, or not updated in GitHub for two days. The question box and
`GET /api/v2/sprint-progress/summary` use the same scoped data. Answers are rule-based; an
LLM can replace `sprint_progress.answer_question` later.

GitHub titles carry effort as `HRS burned/estimated`, for example
`Implement webhook validation ST 05/05 HRS 12/10 (Maya) 06/08 (Renu)`. An unnamed pair applies
only when the issue has one assignee. A named pair matches a unique GitHub login, login prefix,
or the linked user's display name. Link GitHub accounts to AcuityFlow users for member-level
reporting. Title effort replaces worklog effort for a ticket when it is present.

### Burndown sheet

The worksheet follows the team spreadsheet. The sprint header is in days: Working Days,
Holidays, Others, Ticket Estimation & Finalization, Release, PR and Training. Sprint Dev Days
is Working Days minus Holidays minus those activities. Working days and holidays default to the
project calendar. Admins and managers can change the header while the sprint is planned and on
its first day (`PUT /api/v2/sprints/{id}/sheet-configuration`).

Each member has a bandwidth percentage and planned and unplanned leave days
(`PUT /api/v2/sprints/{id}/member-plans/{user_id}`). Every role can edit leave: employees their
own row, managers and admins anyone in their scope. Only managers and admins change bandwidth.
Leave defaults to approved leave requests. A project manager counts as 0% bandwidth unless
they own sprint tickets or a manager sets their bandwidth. Hours available per member are
`round((dev days - planned leave - unplanned leave) x 8 h x bandwidth)`. The team total is the
starting point of the ideal burndown line, which falls evenly over working days. Actual
remaining is available hours minus hours burned in GitHub titles, taken from daily snapshots.

### Retrospective

Managers and admins add, rename, reorder or remove retrospective fields. Every member can add
entries. Each field shows suggestions built from the sprint's visible tickets; members add,
edit or ignore them. `app/retro_suggestions.py` holds the provider interface: register an LLM
provider and set `RETRO_SUGGESTION_PROVIDER` to use it, without changing the routes or UI.

### Daily sprint summary

Use Alembic revision `0019_sprint_member_plans` and keep GitHub polling enabled for the
connected repositories. On every working day after `SPRINT_SUMMARY_HOUR` (default 19) in project
time, the worker queues one report per active sprint for the project's managers. Set
`SPRINT_TEAMS_WEBHOOKS` in the worker environment to a JSON object. Keys are a project UUID
(team chat) or a manager's email (personal chat); values are Teams Workflows webhook URLs on
`logic.azure.com` or `environment.api.powerplatform.com`. Managers that no webhook reaches, or
whose webhook fails, receive the report through the existing Google Workspace email setup.
