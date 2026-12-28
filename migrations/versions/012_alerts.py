"""Source-specific webhook secrets and incident triage."""

from alembic import op

revision = "012"
down_revision = "011"


def upgrade():
    op.execute("""
    ALTER TABLE incidents DROP CONSTRAINT incidents_status_check, ADD CONSTRAINT incidents_status_check
        CHECK(status IN ('new','running','reviewed','failed') OR (scenario='alert' AND status='resolved'));
    CREATE TABLE alert_channels(
        tenant text, application_id uuid, environment text, source text, sealed bytea NOT NULL,
        issued_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(tenant,application_id,environment,source),
        FOREIGN KEY(tenant,application_id) REFERENCES applications ON DELETE CASCADE);
    CREATE TABLE alerts(
        tenant text, case_id text, application_id uuid NOT NULL, environment text NOT NULL,
        source text NOT NULL, service text NOT NULL, fingerprint text NOT NULL, trace_id text,
        severity text NOT NULL CHECK(severity IN ('critical','high','medium','low')),
        team text NOT NULL, occurrences bigint NOT NULL DEFAULT 1,
        last_seen timestamptz NOT NULL DEFAULT now(), due_at timestamptz NOT NULL,
        acknowledged_at timestamptz, resolved_at timestamptz,
        PRIMARY KEY(tenant,case_id), FOREIGN KEY(tenant,case_id) REFERENCES incidents);
    CREATE INDEX alerts_group ON alerts(tenant,application_id,environment,source,fingerprint,last_seen DESC);
    CREATE INDEX alerts_queue ON alerts(tenant,last_seen DESC);
    """)
    for table in ("alert_channels", "alerts"):
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
        CREATE POLICY isolation ON {table} TO clientops_north,clientops_south
            USING(current_user::text='clientops_'||tenant);
        CREATE POLICY workspace_scope ON {table} TO clientops_workspace
            USING(tenant ~ '^org_[0-9a-f]{{32}}$' AND tenant=current_setting('clientops.tenant',true));
        GRANT SELECT,INSERT,UPDATE ON {table} TO clientops_north,clientops_workspace;
        GRANT SELECT ON {table} TO clientops_south;
        """)
    op.execute("GRANT DELETE ON alert_channels TO clientops_north,clientops_workspace")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT FROM alerts) THEN
        RAISE EXCEPTION 'Preserve incident triage data before downgrade'; END IF; END $$;
        ALTER TABLE incidents DROP CONSTRAINT incidents_status_check, ADD CONSTRAINT incidents_status_check CHECK(status IN ('new','running','reviewed','failed'));
        DROP TABLE alert_channels,alerts""")
