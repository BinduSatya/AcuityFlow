"""Merge the ticket management and daily email report migration branches."""

revision = "0015_merge_ticket_delivery"
down_revision = ("0012_ticket_management", "0014_daily_email_reports")


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
