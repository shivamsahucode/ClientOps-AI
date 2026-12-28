"""Cover tenant status counts and filtered incident history."""

from alembic import op

revision = "021"
down_revision = "020"


def upgrade():
    op.execute(
        "CREATE INDEX incident_status_history ON incidents (tenant, status, created_at DESC, id)"
    )


def downgrade():
    op.execute("DROP INDEX incident_status_history")
