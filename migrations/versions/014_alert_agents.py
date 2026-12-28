"""Latest tenant-isolated investigation on each real alert."""

from alembic import op

revision = "014"
down_revision = "013"


def upgrade():
    op.execute("ALTER TABLE alerts ADD COLUMN ai_job jsonb")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT FROM alerts WHERE ai_job IS NOT NULL) THEN
    RAISE EXCEPTION 'Preserve alert investigations before downgrade'; END IF; END $$;
    ALTER TABLE alerts DROP COLUMN ai_job""")
