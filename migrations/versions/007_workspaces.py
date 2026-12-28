"""Workspace directory and transaction-scoped isolation for self-service tenants."""

from alembic import op
from psycopg import sql

from clientops.dbconfig import password

revision = "007"
down_revision = "006"
tables = (
    "tenants",
    "incidents",
    "investigations",
    "events",
    "agent_runs",
    "hypotheses",
    "evidence",
    "access_log",
    "delegations",
    "users",
    "memberships",
    "team_invites",
    "patches",
    "approvals",
    "organizations",
    "workspace_members",
)
roles = "clientops_workspace,clientops_north,clientops_south"


def upgrade():
    op.get_bind().connection.driver_connection.execute(
        sql.SQL("CREATE ROLE clientops_workspace LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}").format(
            sql.Literal(password("workspace"))
        )
    )
    op.execute("""
    CREATE TABLE organizations(
        tenant text PRIMARY KEY REFERENCES tenants, name text NOT NULL, workspace text NOT NULL);
    CREATE TABLE workspace_members(
        tenant text REFERENCES tenants, subject text PRIMARY KEY, email text,
        id uuid DEFAULT gen_random_uuid() UNIQUE NOT NULL,
        role text NOT NULL CHECK(role IN ('support','investigator','auditor','admin','disabled')),
        owner boolean NOT NULL DEFAULT false, CHECK(NOT owner OR role='admin'),
        FOREIGN KEY(tenant,subject) REFERENCES users(tenant,subject));
    CREATE UNIQUE INDEX one_workspace_owner ON workspace_members(tenant) WHERE owner;
    INSERT INTO organizations SELECT tenant,initcap(tenant),initcap(tenant) FROM tenants;
    INSERT INTO users(tenant,subject) SELECT tenant,subject FROM team_invites WHERE subject IS NOT NULL ON CONFLICT DO NOTHING;
    INSERT INTO workspace_members(tenant,subject,role)
        SELECT tenant,subject,'support' FROM team_invites WHERE subject IS NOT NULL;
    """)
    for table in ("organizations", "workspace_members"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY isolation ON {table} TO clientops_north,clientops_south USING (current_user::text='clientops_'||tenant)"
        )
    for table in tables:
        op.execute(f"""CREATE POLICY workspace_scope ON {table} TO clientops_workspace
            USING (tenant ~ '^org_[0-9a-f]{{32}}$' AND tenant=current_setting('clientops.tenant',true))""")
    op.execute(f"""
        CREATE POLICY lookup_subject ON workspace_members FOR SELECT TO clientops_workspace
            USING(subject=current_setting('clientops.subject',true));
        GRANT SELECT ON {",".join(tables)} TO clientops_workspace;
        GRANT INSERT ON tenants,incidents,investigations,events,evidence,hypotheses,access_log TO clientops_workspace;
        GRANT UPDATE(status,result) ON incidents TO clientops_workspace;
        GRANT UPDATE(status,finished_at) ON investigations TO clientops_workspace;
        GRANT INSERT(tenant,case_id,run_id,agent),UPDATE(status,finished_at) ON agent_runs TO clientops_workspace;
        GRANT INSERT(tenant,case_id,subject,roles),UPDATE(run_id) ON delegations TO clientops_workspace;
        GRANT INSERT(tenant,digest,email_digest,inviter),UPDATE(subject,accepted_at) ON team_invites TO clientops_workspace;
        GRANT INSERT ON organizations TO clientops_workspace;
        GRANT INSERT(tenant,subject) ON users TO {roles};
        GRANT SELECT,UPDATE(name,workspace) ON organizations TO {roles};
        GRANT SELECT,INSERT,UPDATE(role) ON workspace_members TO {roles};
    """)


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT FROM tenants WHERE tenant LIKE 'org_%') THEN
        RAISE EXCEPTION 'Export and remove custom organizations before downgrade'; END IF; END $$""")
    op.execute("DROP TABLE workspace_members,organizations")
    op.execute("REVOKE INSERT(tenant,subject) ON users FROM clientops_north,clientops_south")
    for table in tables[:-2]:
        op.execute(f"DROP POLICY workspace_scope ON {table}")
    op.execute("DROP OWNED BY clientops_workspace")
    op.execute("DROP ROLE clientops_workspace")
