"""Link review goals and retain a versioned record of progress."""

from alembic import op

revision = "0021_native_review_support"
down_revision = "0020_native_review_workflow"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE review.reviews ADD CONSTRAINT review_employee_pair_uq UNIQUE (id,employee_id);
        ALTER TABLE review.goals ADD COLUMN review_id uuid;
        ALTER TABLE review.goals ADD CONSTRAINT review_goal_employee_fk
            FOREIGN KEY (review_id,employee_id) REFERENCES review.reviews(id,employee_id);
        CREATE INDEX review_goal_review_idx ON review.goals(review_id) WHERE review_id IS NOT NULL;

        CREATE TABLE review.goal_progress (
            goal_id uuid NOT NULL REFERENCES review.goals(id),
            version integer NOT NULL CHECK (version > 0),
            actor_id uuid NOT NULL REFERENCES people.users(id),
            state text NOT NULL CHECK (state IN ('active','completed','cancelled')),
            progress numeric(12,4) CHECK (progress BETWEEN 0 AND 100),
            note text,
            recorded_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (goal_id,version)
        );
        GRANT SELECT, INSERT ON review.goal_progress TO acuity_api
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE review.goal_progress;
        ALTER TABLE review.goals DROP COLUMN review_id;
        ALTER TABLE review.reviews DROP CONSTRAINT review_employee_pair_uq
    """)
