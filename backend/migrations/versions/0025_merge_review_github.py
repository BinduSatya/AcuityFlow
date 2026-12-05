"""Merge the review workspace and GitHub comment copy migration branches."""

revision = "0025_merge_review_github"
down_revision = ("0024_github_comment_copies", "0024_review_workspace")


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
