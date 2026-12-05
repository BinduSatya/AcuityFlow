"""Retire duplicate current issue fields from mapped legacy GitHub bindings."""

from alembic import op

revision = "0027_github_binding_cleanup"
down_revision = "0026_org_project_management"


def upgrade() -> None:
    # Only canonical-linked rows can be retired. Unmatched legacy imports remain
    # readable and can be reconciled before a later cleanup pass.
    op.execute("""
        UPDATE integration.external_records r SET
            title=NULL,state=NULL,
            data=jsonb_build_object('_fingerprints',jsonb_build_object(
                'title',encode(digest((r.data->'title')::text,'sha256'),'hex'),
                'description',encode(digest((r.data->'description')::text,'sha256'),'hex'),
                'state',encode(digest((r.data->'state')::text,'sha256'),'hex')
            ))
        FROM work.work_items w
        JOIN integration.github_items g ON g.id=w.github_item_id
        JOIN integration.github_repositories repo ON repo.github_id=g.repository_id
        JOIN integration.external_records parent ON parent.kind='repository'
            AND parent.external_id=repo.github_id::text
        WHERE r.kind='issue' AND r.item_id=w.id AND r.parent_id=parent.id
          AND r.connection_id=parent.connection_id
          AND r.issue_number=g.number AND r.external_id=g.github_issue_id::text
          AND r.data ?& ARRAY['title','description','state'];
    """)


def downgrade() -> None:
    # Restore the legacy projection from the canonical current item. Historical
    # fingerprints cannot recover a prior provider version; agreed_data remains.
    op.execute("""
        UPDATE integration.external_records r SET
            title=g.title,state=g.state,
            data=jsonb_build_object('title',g.title,'description',g.body,'state',g.state)
        FROM work.work_items w
        JOIN integration.github_items g ON g.id=w.github_item_id
        WHERE r.kind='issue' AND r.item_id=w.id
          AND r.data ? '_fingerprints';
    """)
