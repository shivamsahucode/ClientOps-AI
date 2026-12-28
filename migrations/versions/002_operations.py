"""Tenant-scoped identities, execution history and remediation records."""

from alembic import op

revision = "002"
down_revision = "001"
tables = ("users", "memberships", "integrations", "agent_runs", "patches", "approvals")


def upgrade():
    op.execute("""
    CREATE TABLE users (
        tenant text REFERENCES tenants, id uuid DEFAULT gen_random_uuid(),
        subject text NOT NULL CHECK (length(subject)>0),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant,id), UNIQUE (tenant,subject)
    );
    CREATE TABLE memberships (
        tenant text, user_id uuid, role text CHECK (role IN
            ('admin','support','investigator','reviewer','approver','auditor')),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant,user_id,role),
        FOREIGN KEY (tenant,user_id) REFERENCES users
    );
    CREATE TABLE integrations (
        tenant text REFERENCES tenants, id uuid DEFAULT gen_random_uuid(),
        provider text NOT NULL, name text NOT NULL, credential_ref text,
        enabled boolean NOT NULL DEFAULT false,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant,id), UNIQUE (tenant,provider,name)
    );
    CREATE TABLE agent_runs (
        tenant text, case_id text, run_id uuid, id uuid DEFAULT gen_random_uuid(),
        agent text NOT NULL, started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        finished_at timestamptz, status text NOT NULL DEFAULT 'running',
        PRIMARY KEY (tenant,case_id,run_id,id),
        FOREIGN KEY (tenant,case_id,run_id) REFERENCES investigations,
        CHECK ((status='running' AND finished_at IS NULL) OR
               (status IN ('succeeded','failed','cancelled') AND finished_at IS NOT NULL))
    );
    CREATE TABLE patches (
        tenant text, case_id text, run_id uuid, id uuid DEFAULT gen_random_uuid(),
        repository text NOT NULL, base_revision text NOT NULL, artifact_ref text NOT NULL,
        digest text NOT NULL CHECK(length(digest)>0), created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant,case_id,run_id,id),
        FOREIGN KEY (tenant,case_id,run_id) REFERENCES investigations
    );
    CREATE TABLE approvals (
        tenant text, case_id text, run_id uuid, patch_id uuid, user_id uuid,
        role text NOT NULL DEFAULT 'approver' CHECK(role='approver'),
        action text NOT NULL CHECK(action='draft_pr'),
        decision text NOT NULL CHECK(decision IN ('approved','rejected','revision_requested')),
        decided_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant,case_id,run_id,patch_id,user_id,action),
        FOREIGN KEY (tenant,case_id,run_id,patch_id) REFERENCES patches,
        FOREIGN KEY (tenant,user_id,role) REFERENCES memberships
    );
    """)
    for table in tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY isolation ON {table}
            USING (current_user::text = 'clientops_' || tenant)
            WITH CHECK (current_user::text = 'clientops_' || tenant)""")
        op.execute(f"GRANT SELECT ON {table} TO clientops_north, clientops_south")
    op.execute("""GRANT INSERT(tenant,case_id,run_id,agent), UPDATE(status,finished_at)
        ON agent_runs TO clientops_north,clientops_south""")


def downgrade():
    for table in reversed(tables):
        op.execute(f"DROP TABLE {table}")
