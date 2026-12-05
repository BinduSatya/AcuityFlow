# AcuityFlow Phase 2 — Jira-based seed and integration bundle

## Start here
This is an offline, deterministic seed package for the existing approved 40-table PostgreSQL Phase 2 baseline. The primary dataset is based on the supplied `Jira (1).csv`; it is not the teammate's separate 91-collection demo. Do not merge both fixtures automatically.

1. Extract this folder into the repository. Read `docs/CODEX_PROMPT.md` and `docs/AWS_AND_CUTOVER.md`.
2. Run `python code/validate_seed.py` to validate the supplied data. The generated files are already included; `python code/build_seed.py` regenerates them if necessary. Windows may require `tzdata` for non-UTC timezone names.
3. Use the existing reconstructed 40-table baseline and repository migrations. Compare actual column names, hardening constraints, status vocabulary, application identity mapping, and role definitions before import. Do not replace the baseline with the teammate's JSON schema.
4. Set `PHASE2_SEED_DSN` in the existing secret/config mechanism for a separate Phase 2 database. Install `psycopg[binary]` only if needed. Run `python code/import_postgres.py --confirm-db-name <actual-isolated-db-name>` (transactional dry run). Then run with `--apply` after the dry run succeeds. Repeat the apply and verify all rows match and no duplicate rows appear. Do not run on the legacy POC database.
5. Map logins using `data/login_manifest.json` and the application's real authentication code. Use securely configured test passwords; there are no credentials in this package. Run the live tests in `docs/TEST_GUIDE.md` and the cutover gates.

## Contents
- `source/Jira (1).csv`: original supplied Jira export; private source, never upload as KB content.
- `data/phase2_rows.json`: deterministic insert payload (765 rows over 16 tables; baseline role and permission seeds remain separate).
- `data/jira_normalized.json`: original ticket content and source provenance, with synthetic allocations explicitly separated.
- `data/seed_manifest.json`: source SHA-256, counts, assumptions, status map, IDs and expected allocations.
- `data/login_manifest.json`: 15 synthetic accounts, IDs, role and membership mappings; not password hashes.
- `data/kb_review_draft/`: 89 local text drafts plus 89 `.metadata.json` files, canonical UUIDs and revision/hash metadata. **NOT approved for upload**: automated redaction is preliminary, not comprehensive. Review source content for secrets and cross-scope references; regenerate metadata and hashes after redaction. Use the repository's canonical exporter if its contract differs.
- `data/kb_review_manifest.json`: draft hashes and explicit review gate.
- `code/build_seed.py`, `code/validate_seed.py`, `code/import_postgres.py`: generator, offline validation, guarded PostgreSQL importer.
- `reference/`: teammate's two original JSON fixtures and relevant scripts, unmodified, for mapping/reference only. Some need the original application modules. Do not execute legacy reset or S3-upload helpers automatically.
- `docs/`: prompt, testing and AWS cutover runbook, recorded offline validation.

## Source vs fixture
All 89 Jira keys, 99 comments, 43 raw worklog entries and 92 attachment references are retained. 76 originally assigned tickets receive synthetic assignees, 13 remain unassigned. Original source project GRR is preserved in provenance; the two demo project scopes are synthetic. Original parent groups GRR-49/GRR-48 go to A; other parent groups go to B. A has 45 tickets, B 44. Raw worklog author identifiers are not verified against user accounts; the 41 aggregate work-entry rows have explicitly synthetic attribution and approval. No source attachments were downloaded. No real GitHub PR/commit data, real sprint dates, sprint-close status history, or story points were fabricated. Required unknown minute fields are zero placeholders with known=false flags. A synthetic empty Sprint 4 in B tests ambiguity. Source timestamps have no offset; UTC is an explicit assumption until verified. Demo roles and email addresses are not real user identities.

## Validation boundary
Offline validation was run successfully. Python syntax checks passed. This environment did not have a live PostgreSQL instance, the user's application repository, AWS access, or the Phase 2 checkpoint implementation, so database loading, application compatibility, real authentication, Bedrock/AgentCore, live KB ingestion and latency are **not verified**. Codex must perform these gates in the actual repository. Do not change constraints or invent data to make assertions pass. No AWS operations have been performed.
