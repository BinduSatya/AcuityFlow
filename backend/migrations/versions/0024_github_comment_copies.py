"""Retire duplicate native copies of canonical GitHub conversation comments."""

from alembic import op

revision = "0024_github_comment_copies"
down_revision = "0023_canonical_github"


def upgrade() -> None:
    # Only retire a copy when its canonical comment and canonical issue are linked
    # to the same native work item. Unmatched legacy rows stay available.
    # One statement with CTEs: the migration role cannot create temporary tables.
    # Every CTE sees the pre-update snapshot, so the delete ignores the records
    # this statement retires when checking for remaining references.
    op.execute("""
        WITH copies AS (
            SELECT DISTINCT r.id AS record_id, r.comment_id
            FROM integration.external_records r
            JOIN work.work_comments c ON c.id=r.comment_id AND c.source='github'
            JOIN work.work_items w ON w.id=r.item_id
            JOIN integration.github_comments gc ON gc.item_id=w.github_item_id
                AND gc.kind='conversation' AND gc.github_id::text=r.external_id
            WHERE r.kind='comment' AND r.comment_id IS NOT NULL
              AND r.author_identity_id IS NOT NULL
        ), retired AS (
            UPDATE integration.external_records r
            SET comment_id=NULL,
                data=r.data || jsonb_build_object('canonical_comment_retired',true)
            FROM copies copy WHERE r.id=copy.record_id
            RETURNING copy.comment_id
        )
        DELETE FROM work.work_comments c
        USING (SELECT DISTINCT comment_id FROM retired) copy
        WHERE c.id=copy.comment_id AND c.source='github'
          AND NOT EXISTS (
            SELECT FROM integration.external_records r
            WHERE r.comment_id=c.id
              AND r.id NOT IN (SELECT record_id FROM copies)
          );
    """)


def downgrade() -> None:
    # Recreate the legacy projection before 0023 removes canonical tables.
    op.execute("""
        DO $$
        DECLARE entry record;
        DECLARE restored_id uuid;
        BEGIN
          FOR entry IN
            SELECT r.id AS record_id,r.item_id,r.author_identity_id,
                   gc.body,gc.created_at,gc.provider_updated_at,gc.synced_at
            FROM integration.external_records r
            JOIN work.work_items w ON w.id=r.item_id
            JOIN integration.github_comments gc ON gc.item_id=w.github_item_id
                AND gc.kind='conversation' AND gc.github_id::text=r.external_id
            WHERE r.kind='comment' AND r.comment_id IS NULL
              AND r.data->>'canonical_comment_retired'='true'
              AND r.author_identity_id IS NOT NULL
          LOOP
            INSERT INTO work.work_comments
              (item_id,external_author_id,body,posted_at,edited_at,source)
            VALUES (entry.item_id,entry.author_identity_id,entry.body,
                    coalesce(entry.created_at,entry.synced_at),
                    entry.provider_updated_at,'github')
            RETURNING id INTO restored_id;
            UPDATE integration.external_records
            SET comment_id=restored_id,data=data - 'canonical_comment_retired'
            WHERE id=entry.record_id;
          END LOOP;
        END $$;
    """)
