"""OTLP write credentials and bounded tenant-scoped application observations."""

from alembic import op

revision = "011"
down_revision = "010"


def upgrade():
    op.execute("""
    CREATE TABLE telemetry_keys(
      tenant text, application_id uuid, environment text CHECK(environment IN ('development','staging','production')),
      digest bytea NOT NULL, issued_at timestamptz DEFAULT now(),
      PRIMARY KEY(tenant,application_id,environment),
      FOREIGN KEY(tenant,application_id) REFERENCES applications ON DELETE CASCADE);
    CREATE TABLE telemetry_samples(
      tenant text, service_id uuid, seq bigint GENERATED ALWAYS AS IDENTITY,
      received_at timestamptz DEFAULT clock_timestamp(), signal text NOT NULL,
      trace_id text, failed boolean NOT NULL, detail jsonb NOT NULL,
      PRIMARY KEY(tenant,service_id,seq),
      FOREIGN KEY(tenant,service_id) REFERENCES services ON DELETE CASCADE);
    CREATE INDEX trace_lookup ON telemetry_samples(tenant,trace_id) WHERE trace_id IS NOT NULL;
    """)
    for table in ("telemetry_keys", "telemetry_samples"):
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
        CREATE POLICY isolation ON {table} TO clientops_north,clientops_south
            USING(current_user::text='clientops_'||tenant);
        CREATE POLICY workspace_scope ON {table} TO clientops_workspace
            USING(tenant ~ '^org_[0-9a-f]{{32}}$' AND tenant=current_setting('clientops.tenant',true));
        GRANT SELECT ON {table} TO clientops_south;
        GRANT SELECT,INSERT,DELETE ON {table} TO clientops_north,clientops_workspace;
        """)
    op.execute(
        "GRANT UPDATE(digest,issued_at) ON telemetry_keys TO clientops_north,clientops_workspace"
    )


def downgrade():
    op.execute("DROP TABLE telemetry_samples,telemetry_keys")
