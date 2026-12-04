# JSON data contract

The supplied reference seed at `backend/data/seed/acuityflow.json` is a byte-for-byte copy of the attached JSON. The default app seed is `backend/data/seed/acuityflow_demo_8_users.json`, derived from that reference and containing eight active accounts, two distinct manager projects, five cross-project contributors and their assigned work. The first bootstrap validates the envelope, per-table IDs, selected references, and organisation consistency, then creates `backend/data/runtime/state.json` with salted password hashes for active demo accounts. Later starts read the runtime only. Neither seed receives runtime writes.

Each runtime transaction holds a process lock, edits a deep copy, validates it, and atomically replaces the runtime file after a flush and fsync. Exceptions leave in-memory and on-disk state unchanged. Multiple writer processes are unsupported. The current validator covers central project, identity, ticket, worklog, leave, and session references; the remaining seed collections still need typed row models and complete referential checks before migration.

Durations are integer minutes. Seed instants are ISO 8601 values with offsets. Ticket versions are incremented on applied writes. Simulated provider records and pending commands are separate from canonical tickets. Closed sprint snapshots are read from stored rows; there is no reconstruction from current ticket status.

