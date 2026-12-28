"""Latest sandbox outcomes for each indexed revision."""

from alembic import op

revision = "016"
down_revision = "015"


def upgrade():
    op.execute(
        "ALTER TABLE code_indexes ADD COLUMN sandbox_results jsonb NOT NULL DEFAULT '{}'::jsonb"
    )


def downgrade():
    op.execute("ALTER TABLE code_indexes DROP COLUMN sandbox_results")
