"""Grant API access to relational identity and the append-only audit log."""

from alembic import op

revision = "0003_relational_identity"
down_revision = "0002_demo_state"


def upgrade() -> None:
    op.execute("GRANT USAGE ON SCHEMA people, ops TO acuity_api")
    op.execute(
        """
        GRANT SELECT, INSERT,
            UPDATE (status, password_hash, last_login_at, updated_at, version)
        ON people.users TO acuity_api
        """
    )
    op.execute(
        """
        GRANT SELECT, INSERT, UPDATE (revoked_at, used_at, updated_at, version)
        ON people.auth_tokens TO acuity_api
        """
    )
    op.execute("GRANT SELECT, INSERT, UPDATE (valid_to) ON people.user_roles TO acuity_api")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE (is_active, updated_at, version) ON people.roles TO acuity_api"
    )
    op.execute("GRANT SELECT ON people.permissions TO acuity_api")
    # Deferred eligibility guards run using the API role's access.
    op.execute(
        "GRANT SELECT ON people.memberships, people.projects, people.handovers TO acuity_api"
    )
    op.execute("GRANT SELECT, INSERT, DELETE ON people.role_permissions TO acuity_api")
    op.execute("GRANT INSERT ON ops.history TO acuity_api")
    op.execute(
        "CREATE INDEX auth_tokens_active_user_kind ON people.auth_tokens (user_id, kind) "
        "WHERE revoked_at IS NULL AND used_at IS NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX people.auth_tokens_active_user_kind")
    op.execute("REVOKE INSERT ON ops.history FROM acuity_api")
    op.execute("REVOKE SELECT, INSERT, DELETE ON people.role_permissions FROM acuity_api")
    op.execute("REVOKE SELECT ON people.permissions FROM acuity_api")
    op.execute(
        "REVOKE SELECT ON people.memberships, people.projects, people.handovers FROM acuity_api"
    )
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE (is_active, updated_at, version) "
        "ON people.roles FROM acuity_api"
    )
    op.execute("REVOKE SELECT, INSERT, UPDATE (valid_to) ON people.user_roles FROM acuity_api")
    op.execute(
        """
        REVOKE SELECT, INSERT, UPDATE (revoked_at, used_at, updated_at, version)
        ON people.auth_tokens FROM acuity_api
        """
    )
    op.execute(
        """
        REVOKE SELECT, INSERT, UPDATE (status, password_hash, last_login_at, updated_at, version)
        ON people.users FROM acuity_api
        """
    )
    op.execute("REVOKE USAGE ON SCHEMA people, ops FROM acuity_api")
