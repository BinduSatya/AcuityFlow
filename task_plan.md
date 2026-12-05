# Project status inventory

## Goal
On a new feature branch, reconcile the full PRD and workbooks against Rishendra RIS-01–RIS-06, complete the implementation and documentation work, and verify acceptance gates.

## Phases
- [complete] 1. Inventory repository docs, working tree, and branch topology.
- [complete] 2. Compare branch changes and completion state against project docs.
- [complete] 3. Produce prioritized task lists with blockers and evidence.
- [complete] 4. Read the uploaded PRD handbook and all Excel workbooks; reconcile tasks with current code/docs.
- [complete] 5. Create `rishendra/complete-prd-work` and delegate independent RIS/doc audits.
- [complete] 6. Close actionable implementation and documentation gaps from RIS-01–RIS-06.
- [complete] 7. Run the backend acceptance suite and document remaining external blockers.

## Verification
- Full backend suite: 90 passed (`PYTHONPATH=/tmp/acf-test-deps:. python3 -m pytest -q`, from `backend/`), including the P0 handoff test; the final run finished outside the sandbox in 141.09 seconds.
- Ruff: `ruff check app tests` passed; all 18 changed Python files passed `ruff format --check`.
- `git diff --check` passed. Repository-wide format check still flags unchanged `backend/tests/test_core.py`.
- Remaining integrated gates: live GitHub sandbox credentials/account proof, PostgreSQL migrations and two-tenant fixture, shared Compose worker/email preview, frontend workflow integration, and Bedrock/review contract sign-off.

## Errors encountered
| Error | Attempt | Resolution |
|---|---:|---|
| `python-docx` unavailable | 1 | Read DOCX OpenXML with Python stdlib; used `openpyxl` for XLSX. |
| Shell/Python quoting errors while updating notes | 2 | Retried using a quoted heredoc and corrected the Python string; no source files changed. |
| Backend TestClient stalled in sandbox | 1 | Re-ran the final full suite outside the sandbox; 90 tests passed. |

## PostgreSQL and container deployment

- [complete] 8. Reconcile the revised DDL with the current API and deployment.
- [complete] 9. Implement migrations, PostgreSQL persistence, and deployment images.
- [complete] 10. Verify schema, permissions, API persistence, and container startup.

## Container verification

- PostgreSQL 16.16 has 40 documented business tables across six schemas, the expected RBAC grants, and all three extensions.
- A disposable upgrade, downgrade, and re-upgrade succeeded. SQL integrity, API restart persistence, transaction concurrency and rollback checks passed.
- All 90 backend tests passed in Docker. The final image also passed the two targeted retention and reset tests and started successfully with retained data.
- Direct Docker access was restricted in the sandbox. The approved Docker commands performed the verification. The local pytest run stalled in the sandbox and was stopped after the container run superseded it.

## Relational workflows, durable jobs, and S3

- [complete] 11. Implement native identity, work, and review workflows.
- [complete] 12. Integrate durable PostgreSQL jobs and private S3 storage.
- [complete] 13. Verify the combined images, API, job handling, and AWS access.

## Frontend v2 and GitHub issue sync

- [complete] 14. Migrate the existing frontend to native v2.
- [complete] 15. Implement GitHub polling and outbound issue sync.
- [complete] 16. Verify the frontend and durable sync paths.

## Google Workspace email delivery

- [x] Read the mail requirements and delegate SMTP, identity and daily workflow integration.
- [x] Add durable email jobs and connect review lifecycle events.
- [x] Verify delivery behavior with mocked SMTP, PostgreSQL role checks and repository tests.

## Automatic personal GitHub sync

- [x] Trace the native account link and installation flows.
- [x] Load a user-scoped issue and pull request view when the GitHub page opens.
- [x] Verify access scoping, pagination, and the frontend build.

## GitHub work across authorized repositories

- [x] Identify why the account page omits work from installed repositories.
- [x] Automatically load recent issues and pull requests for each authorized repository.
- [x] Verify multiple installations, isolated errors, and the existing repository browser.
