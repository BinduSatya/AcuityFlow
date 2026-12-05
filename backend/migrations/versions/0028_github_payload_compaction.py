"""Remove fields already stored in typed canonical GitHub columns from JSON."""

from alembic import op

revision = "0028_github_payload_compaction"
down_revision = "0027_github_binding_cleanup"


def upgrade() -> None:
    op.execute("UPDATE integration.github_items SET data=data - ARRAY['id','number','title','body','state']")
    op.execute("UPDATE integration.github_comments SET data=data - ARRAY['id','body']")
    op.execute("UPDATE integration.github_reviews SET data=data - ARRAY['id','body','state']")
    op.execute("UPDATE integration.github_projects SET data=data - ARRAY['id','title']")


def downgrade() -> None:
    op.execute("""UPDATE integration.github_items SET data=data ||
        jsonb_build_object('number',number,'title',title,'body',body,'state',state)""")
    op.execute("""UPDATE integration.github_comments SET data=data ||
        jsonb_build_object('id',github_id,'body',body)""")
    op.execute("""UPDATE integration.github_reviews SET data=data ||
        jsonb_build_object('id',github_id,'body',body,'state',state)""")
    op.execute("""UPDATE integration.github_projects SET data=data ||
        jsonb_build_object('id',node_id,'title',title)""")
