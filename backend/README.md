# AcuityFlow backend prototype

> **Current status (4 December 2026):** The backend and live workspace support local signup/verification, atomic bulk invitations, password reset, organisation switching, manual project and sprint planning/reopening, ticket assignments/comments/dependencies, explicit remaining effort, leave cancellation, versioned capacity and burndown snapshots, local scheduled check-in/report jobs, deterministic scoped chat with confirmed manual ticket actions, evidence, retrospectives, review template/cycle creation, reviewer exception resolution, scoring, approval/publication, submitted form returns, versioned result corrections, private individual/cycle PDF/DOCX/XLSX exports and image attachments, expired credential/export cleanup, and GitHub issue sync, signed webhooks and optional verified issue writes. Run `python -m pytest -q`, `python -m ruff check .`, and `python -m ruff format --check .` in `backend`; run `npm.cmd test` and `npm.cmd run build` in `frontend`. The full requested backend remains incomplete; see `docs/backend-progress.md`. Signup verification and password reset tokens are shown locally in this development-only demo; they are not emailed.

This JSON-backed local backend reads the immutable supplied seed and writes a separate runtime file. It supports the workflows listed above, along with leave/capacity, worklogs and simulated ticket writes. Simulated writes enter an outbox and become visible after an authorised manager runs local sync. The GitHub adapter contacts GitHub only when explicitly configured and invoked. Do not use this backend in production or run more than one writer process.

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

The frontend uses the live backend API by default at `http://localhost:8000/api/v1`. Set `VITE_API_BASE_URL` only if the backend runs elsewhere. The former frontend mock mode and fixture data have been removed.

## Optional GitHub issue import and local scheduler

Set `GITHUB_TOKEN` and `GITHUB_WEBHOOK_SECRET` in the backend environment. The token stays server side. An authorised project manager connects a repository with `POST /api/v1/integrations/github` using `{"project_id":"proj-gh","owner":"owner","repo":"repo"}`. Then call `POST /api/v1/integrations/{connectionId}/sync` to import up to 1,000 issues. Configure the repository's GitHub webhook URL as `/api/v1/integrations/{connectionId}/webhook`, select the `issues` event, and use the same webhook secret. Connections default to read-only. To create or update GitHub issues, enable writes when connecting the repository and link the employee’s verified GitHub account. See [provider capabilities and write setup](../docs/provider-capabilities.md). The default simulated fixture still works without credentials.

Set `CLOCK_MODE=realtime` and `SCHEDULER_ENABLED=true` to run the single-process local scheduler every `SCHEDULER_INTERVAL_SECONDS` (default 60). It runs due check-ins/reports on project workdays, captures active sprint snapshots, and cleans up expired tokens and one-hour export files. The default fixed demo clock is intended for repeatable tests and walkthroughs. An Admin can trigger the same jobs with `POST /api/v1/jobs/run-due` and cleanup with `POST /api/v1/retention/run-now`. Keep one backend writer process.

The active demo seed has eight accounts: Alex (`admin@example.test`, Admin), Priya (`priya@example.test`, Manager of Nova Demo), Daniel (`daniel@example.test`, Manager of Internal Operations), and five Contributors: Mira, Leo, Sam, Taylor and Jordan. See [frontend sign-ins](../frontend/README.md#local-demo-sign-ins) for every email. Every contributor belongs to both projects. The password is never copied into the seed. If a runtime file exists from an earlier run, it retains the old accounts and password hashes until explicitly reset.

## Verify

```powershell
python -m pytest -q
ruff check .
```

Runtime data under `data/runtime` is gitignored. To reset, stop the server and run `python -m scripts.reset_demo --confirm RESET_DEMO`. The script backs up `state.json`, then bootstraps a fresh runtime from the immutable seed. This discards local demo mutations in active state; generated attachments and exports remain on disk for manual review and cleanup.

See [backend progress](../docs/backend-progress.md) for implemented and missing requirements. The default fixture runs locally. A write-enabled GitHub connection can create and update sandbox issues using verified employee permissions. AI and notification delivery remain local.

