"""Repository snapshots scoped to registered services."""

from alembic import op

revision = "015"
down_revision = "014"


def upgrade():
    op.execute("""
    CREATE TABLE code_indexes(
        tenant text, service_id uuid, repository text, revision text NOT NULL,
        files jsonb NOT NULL, indexed_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(tenant,service_id,repository),
        FOREIGN KEY(tenant,service_id) REFERENCES services ON DELETE CASCADE);
    ALTER TABLE code_indexes ENABLE ROW LEVEL SECURITY;
    ALTER TABLE code_indexes FORCE ROW LEVEL SECURITY;
    CREATE POLICY isolation ON code_indexes TO clientops_north,clientops_south
        USING(current_user::text='clientops_'||tenant);
    CREATE POLICY workspace_scope ON code_indexes TO clientops_workspace
        USING(tenant ~ '^org_[0-9a-f]{32}$' AND tenant=current_setting('clientops.tenant',true));
    GRANT SELECT,INSERT,UPDATE,DELETE ON code_indexes TO clientops_north,clientops_workspace;
    GRANT SELECT ON code_indexes TO clientops_south;
    """)


def downgrade():
    op.execute("DROP TABLE code_indexes")
