"""Keep the last observation under the receipt's existing tenant policies."""

from alembic import op

revision = "018"
down_revision = "017"


def upgrade():
    op.execute("""
    ALTER TABLE draft_receipts ADD COLUMN lifecycle jsonb;
    GRANT UPDATE(lifecycle) ON draft_receipts TO clientops_north,clientops_workspace;
    """)


def downgrade():
    op.execute("ALTER TABLE draft_receipts DROP COLUMN lifecycle")
