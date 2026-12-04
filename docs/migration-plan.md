# Database migration plan

The confirmed hackathon architecture calls for PostgreSQL with one seeded organisation and tenant-ready keys from the first migration. The current JSON-backed prototype does not meet that architecture gate. See the [PRD delivery trace](product-requirements.md) for migration dependencies and acceptance checks.

No physical database schema or migration has been created. The JSON seed is a logical prototype, not a final count of SQL tables.

Before PostgreSQL work, validate every collection and reference, define typed domain records and tenant-scoped foreign keys, inventory runtime event/version semantics, and exercise the full frontend contract. Export a reviewed manifest of seed and runtime counts, IDs, and source links. Then design normalised rows for identity, project/ticket/sprint memberships, append-only events, evidence, reviews, outbox, and sessions. Reconcile migrated counts and sampled aggregates against JSON, test tenant isolation and transaction boundaries, and keep the JSON prototype read-only during cutover. Backup and rollback requirements need team approval before production migration.

