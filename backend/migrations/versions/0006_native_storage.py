"""Grant scoped append-only access to native objects and work evidence."""

from alembic import op

revision = "0006_native_storage"
down_revision = "0005_relational_work"


def upgrade() -> None:
    op.execute("GRANT USAGE ON SCHEMA intelligence TO acuity_api")
    op.execute("GRANT SELECT, INSERT ON intelligence.evidence, ops.attachments TO acuity_api")
    op.execute("""
        CREATE UNIQUE INDEX work_entry_evidence_revision_uq ON intelligence.evidence
            (source_id,source_revision) WHERE source_kind='work_entry'
    """)


def downgrade() -> None:
    op.execute("DROP INDEX intelligence.work_entry_evidence_revision_uq")
    op.execute("REVOKE SELECT, INSERT ON intelligence.evidence, ops.attachments FROM acuity_api")
    op.execute("REVOKE USAGE ON SCHEMA intelligence FROM acuity_api")
