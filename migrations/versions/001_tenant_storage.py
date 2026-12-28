"""Tenant-isolated incident history."""

from alembic import op
from psycopg import sql

from clientops.dbconfig import password

revision = "001"
down_revision = None
tables = ("tenants", "incidents", "investigations", "evidence", "hypotheses", "events")
roles = "clientops_north, clientops_south"


def upgrade():
    conn = op.get_bind().connection.driver_connection
    for tenant in ("north", "south"):
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}").format(
                sql.Identifier("clientops_" + tenant), sql.Literal(password(tenant))
            )
        )
    op.execute("""
    CREATE TABLE tenants(tenant text PRIMARY KEY);
    INSERT INTO tenants VALUES ('north'),('south');
    CREATE TABLE incidents(
      tenant text REFERENCES tenants, id text, ticket text NOT NULL,
      scenario text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
      status text NOT NULL CHECK(status IN ('new','running','reviewed','failed')),
      result jsonb, PRIMARY KEY(tenant,id));
    CREATE INDEX incident_history ON incidents(tenant,created_at DESC,id);
    CREATE TABLE investigations(
      tenant text, case_id text, run_id uuid DEFAULT gen_random_uuid(),
      started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
      status text NOT NULL CHECK(status IN ('running','reviewed','failed')),
      PRIMARY KEY(tenant,case_id,run_id),
      FOREIGN KEY(tenant,case_id) REFERENCES incidents);
    CREATE UNIQUE INDEX active_run ON investigations(tenant,case_id) WHERE status='running';
    CREATE TABLE evidence(
      tenant text, case_id text, run_id uuid, id uuid DEFAULT gen_random_uuid(),
      source_id text NOT NULL, source text NOT NULL, payload jsonb NOT NULL,
      collected_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY(tenant,case_id,run_id,id), UNIQUE(tenant,case_id,run_id,source_id),
      FOREIGN KEY(tenant,case_id,run_id) REFERENCES investigations);
    CREATE TABLE hypotheses(
      tenant text, case_id text, run_id uuid, kind text CHECK(kind IN ('hypothesis','review')),
      payload jsonb NOT NULL, PRIMARY KEY(tenant,case_id,run_id,kind),
      FOREIGN KEY(tenant,case_id,run_id) REFERENCES investigations);
    CREATE TABLE events(
      tenant text, case_id text, run_id uuid, seq bigint GENERATED ALWAYS AS IDENTITY,
      stage text NOT NULL, at timestamptz NOT NULL DEFAULT now(), detail jsonb NOT NULL,
      PRIMARY KEY(tenant,case_id,seq),
      FOREIGN KEY(tenant,case_id) REFERENCES incidents,
      FOREIGN KEY(tenant,case_id,run_id) REFERENCES investigations);
    """)
    for table in tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        condition = "current_user = ('clientops_' || tenant)::name"
        op.execute(
            f"CREATE POLICY isolation ON {table} USING ({condition}) WITH CHECK ({condition})"
        )
    op.execute(f"GRANT SELECT ON tenants TO {roles}")
    op.execute(
        f"GRANT SELECT,INSERT ON incidents,investigations,events,evidence,hypotheses TO {roles}"
    )
    op.execute(f"GRANT UPDATE(status,result) ON incidents TO {roles}")
    op.execute(f"GRANT UPDATE(status,finished_at) ON investigations TO {roles}")


def downgrade():
    for table in reversed(tables):
        op.execute(f"DROP TABLE {table}")
    op.execute(f"DROP ROLE {roles}")
