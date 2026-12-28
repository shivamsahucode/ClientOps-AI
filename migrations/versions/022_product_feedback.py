"""Tenant-local product feedback with admin acknowledgement."""

from alembic import op

revision = "022"
down_revision = "021"


def upgrade():
    op.execute("""
    CREATE TABLE product_feedback(
        tenant text NOT NULL, id uuid DEFAULT gen_random_uuid(),
        category text NOT NULL, rating smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
        message text NOT NULL CHECK (length(message) BETWEEN 1 AND 1000),
        created_at timestamptz DEFAULT now() NOT NULL, reviewed_at timestamptz,
        PRIMARY KEY(tenant,id));
    CREATE INDEX feedback_inbox ON product_feedback(tenant,created_at DESC,id);
    ALTER TABLE product_feedback ENABLE ROW LEVEL SECURITY;
    ALTER TABLE product_feedback FORCE ROW LEVEL SECURITY;
    CREATE POLICY isolation ON product_feedback TO clientops_north,clientops_south
        USING(current_user::text='clientops_'||tenant);
    CREATE POLICY workspace_scope ON product_feedback TO clientops_workspace
        USING(tenant ~ '^org_[0-9a-f]{32}$' AND tenant=current_setting('clientops.tenant',true));
    GRANT SELECT,INSERT,UPDATE(reviewed_at) ON product_feedback TO clientops_north,clientops_south,clientops_workspace;
    """)


def downgrade():
    op.execute("DROP TABLE product_feedback")
