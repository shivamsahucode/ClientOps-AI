"""Workspace application catalog and service deployments."""

from alembic import op

revision = "010"
down_revision = "009"


def upgrade():
    op.execute("""
    CREATE TABLE applications (
        tenant text REFERENCES tenants, id uuid DEFAULT gen_random_uuid(),
        name text NOT NULL, PRIMARY KEY(tenant,id));
    CREATE UNIQUE INDEX application_name ON applications(tenant,lower(name));
    CREATE TABLE services (
        tenant text, application_id uuid, id uuid DEFAULT gen_random_uuid(),
        name text NOT NULL, environment text NOT NULL CHECK(environment IN ('development','staging','production')),
        repositories text[] NOT NULL, monitoring text[] NOT NULL, dependencies uuid[] NOT NULL,
        health text CHECK(health IN ('up','down','unknown','unavailable')), checked_at timestamptz,
        PRIMARY KEY(tenant,id), FOREIGN KEY(tenant,application_id) REFERENCES applications);
    CREATE UNIQUE INDEX service_name ON services(tenant,application_id,environment,lower(name));
    """)
    for table in ("applications", "services"):
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
        CREATE POLICY isolation ON {table} TO clientops_north, clientops_south
            USING(current_user::text='clientops_'||tenant);
        CREATE POLICY workspace_scope ON {table} TO clientops_workspace
            USING(tenant ~ '^org_[0-9a-f]{{32}}$' AND tenant=current_setting('clientops.tenant',true));
        GRANT SELECT ON {table} TO clientops_south;
        GRANT SELECT,INSERT,UPDATE,DELETE ON {table} TO clientops_north,clientops_workspace;
        """)


def downgrade():
    op.execute("DROP TABLE services,applications")
