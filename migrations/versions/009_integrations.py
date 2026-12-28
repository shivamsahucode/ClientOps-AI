"""Encrypted provider settings and latest connection check."""

from alembic import op

revision = "009"
down_revision = "008"


def upgrade():
    op.execute("""
    ALTER TABLE integrations ADD COLUMN sealed bytea, ADD COLUMN health text,
        ADD COLUMN checked_at timestamptz;
    CREATE POLICY workspace_scope ON integrations TO clientops_workspace
        USING (tenant ~ '^org_[0-9a-f]{32}$' AND tenant=current_setting('clientops.tenant',true));
    GRANT SELECT, INSERT(tenant,provider,name,enabled,sealed),
        UPDATE(enabled,sealed,health,checked_at) ON integrations TO clientops_workspace,clientops_north;
    """)


def downgrade():
    op.execute("""
    DO $$ BEGIN IF EXISTS(SELECT FROM integrations WHERE name='dashboard') THEN
        RAISE EXCEPTION 'Preserve managed settings before downgrade'; END IF; END $$;
    REVOKE SELECT ON integrations FROM clientops_workspace;
    REVOKE INSERT(tenant,provider,name,enabled,sealed), UPDATE(enabled,sealed,health,checked_at)
        ON integrations FROM clientops_workspace,clientops_north;
    DROP POLICY workspace_scope ON integrations;
    ALTER TABLE integrations DROP COLUMN sealed, DROP COLUMN health, DROP COLUMN checked_at;
    """)
