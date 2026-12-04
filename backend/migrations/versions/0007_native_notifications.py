"""Grant scoped access for native in-app check-in reminders."""

from alembic import op

revision = "0007_native_notifications"
down_revision = "0006_native_storage"

WORKER_READS = {
    "ops.settings": "id, kind, setting_key, revision, state, config",
    "people.projects": "id, name, timezone, status, calendar_id",
    "people.memberships": "project_id, user_id, valid_from, valid_to",
    "people.users": "id, status",
    "work.work_entries": "user_id, project_id, kind, business_date",
    "ops.notifications": "id, version, recipient_id, dedupe_key",
}
WORKER_INSERTS = {
    "ops.notifications": (
        "recipient_id, policy_id, channel, state, subject, content, "
        "scheduled_at, sent_at, dedupe_key"
    ),
    "ops.history": ("entity_kind, entity_id, entity_revision, event_type, occurred_at, after_data"),
}
API_NOTIFICATION_UPDATES = "read_at, state, updated_at, version"


def upgrade() -> None:
    op.execute("GRANT USAGE ON SCHEMA people, work TO acuity_worker")
    for table, columns in WORKER_READS.items():
        op.execute(f"GRANT SELECT ({columns}) ON {table} TO acuity_worker")
    for table, columns in WORKER_INSERTS.items():
        op.execute(f"GRANT INSERT ({columns}) ON {table} TO acuity_worker")
    op.execute("GRANT SELECT, INSERT ON ops.settings TO acuity_api")
    op.execute("GRANT SELECT ON ops.notifications TO acuity_api")
    op.execute(f"GRANT UPDATE ({API_NOTIFICATION_UPDATES}) ON ops.notifications TO acuity_api")
    op.execute("""
        CREATE INDEX notifications_recipient_scheduled
        ON ops.notifications (recipient_id, scheduled_at DESC, id DESC)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX ops.notifications_recipient_scheduled")
    op.execute(f"REVOKE UPDATE ({API_NOTIFICATION_UPDATES}) ON ops.notifications FROM acuity_api")
    op.execute("REVOKE SELECT ON ops.notifications FROM acuity_api")
    op.execute("REVOKE SELECT, INSERT ON ops.settings FROM acuity_api")
    for table, columns in WORKER_INSERTS.items():
        op.execute(f"REVOKE INSERT ({columns}) ON {table} FROM acuity_worker")
    for table, columns in WORKER_READS.items():
        op.execute(f"REVOKE SELECT ({columns}) ON {table} FROM acuity_worker")
    op.execute("REVOKE USAGE ON SCHEMA people, work FROM acuity_worker")
