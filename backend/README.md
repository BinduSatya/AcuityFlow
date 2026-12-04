# AcuityFlow backend prototype

> **Current status (4 December 2026):** The backend and live workspace support local invitations/password reset, organisation switching, manual project and sprint planning, ticket assignments/comments/dependencies, explicit remaining effort, leave cancellation, versioned capacity and run-now burndown snapshots, check-in/report jobs, deterministic scoped chat with confirmed manual ticket actions, evidence, retrospectives, review template/cycle creation, reviewer exception resolution, scoring, approval/publication, submitted form returns, versioned result corrections, and private individual/cycle PDF/DOCX/XLSX exports and image attachments. Run `python -m pytest -q`, `python -m ruff check .`, and `python -m ruff format --check .` in `backend`; run `npm.cmd test` and `npm.cmd run build` in `frontend`. The full requested backend remains incomplete; see `docs/backend-progress.md`. No external integration is live. Password reset tokens are shown locally in this development-only demo; they are not emailed.

This JSON-backed local backend reads the immutable supplied seed and writes a separate runtime file. It supports the workflows listed above, along with leave/capacity, worklogs and simulated ticket writes. Simulated writes enter an outbox and become visible after an authorised manager runs local sync. This adapter never contacts GitHub. Do not use this backend in production or run more than one writer process.

## Setup

From `backend` on Windows PowerShell:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
# Optional: copy .env.example to override local settings
```

The default eight-account walkthrough uses `data/seed/acuityflow_demo_8_users.json` and the shared development password `AcuityFlowDemo!2026`. No `.env` file is required. To use another password, set `DEMO_PASSWORD` before the first start. The seed has no usable password hashes; bootstrap writes salted scrypt hashes to the runtime only.

```powershell
python -m scripts.validate_seed
python -m scripts.bootstrap
python -m scripts.export_openapi
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

The frontend uses the live backend API by default at `http://localhost:8000/api/v1`. Set `VITE_API_BASE_URL` only if the backend runs elsewhere. The former frontend mock mode and fixture data have been removed.

The active demo seed has eight accounts: Alex (`admin@example.test`, Admin), Priya (`priya@example.test`, Manager of Nova Demo), Daniel (`daniel@example.test`, Manager of Internal Operations), and five Contributors: Mira, Leo, Sam, Taylor and Jordan. See [frontend sign-ins](../frontend/README.md#local-demo-sign-ins) for every email. Every contributor belongs to both projects. The password is never copied into the seed. If a runtime file exists from an earlier run, it retains the old accounts and password hashes until explicitly reset.

## Verify

```powershell
python -m pytest -q
ruff check .
```

Runtime data under `data/runtime` is gitignored. To reset, stop the server and run `python -m scripts.reset_demo --confirm RESET_DEMO`. The script backs up `state.json`, then bootstraps a fresh runtime from the immutable seed. This discards local demo mutations in active state; generated attachments and exports remain on disk for manual review and cleanup.

See [backend progress](../docs/backend-progress.md) for implemented and missing requirements. No external provider writes, messages, or AI calls occur in this version.

