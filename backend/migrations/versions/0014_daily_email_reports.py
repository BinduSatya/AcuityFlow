"""Grant the daily report worker access to role scope and check-in states."""

from alembic import op

revision = "0014_daily_email_reports"
down_revision = "0013_merge_google_chat_github_users"

WORKER_READS = {
    "people.memberships": "role",
    "people.permissions": "id, code",
    "people.role_permissions": "role_id, permission_id",
    "people.roles": "id, code, is_active",
    "people.user_roles": "user_id, role_id, valid_from, valid_to",
    "work.work_entries": "state",
}


def upgrade() -> None:
    for table, columns in WORKER_READS.items():
        op.execute(f"GRANT SELECT ({columns}) ON {table} TO acuity_worker")


def downgrade() -> None:
    for table, columns in WORKER_READS.items():
        op.execute(f"REVOKE SELECT ({columns}) ON {table} FROM acuity_worker")
