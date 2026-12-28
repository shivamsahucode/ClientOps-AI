"""Demo identities, decision log and single-run delegations."""

import sqlalchemy as sa
from alembic import op

revision = "003"
down_revision = "002"
accounts = [
    "north-investigator",
    "north-support",
    "north-auditor",
    "south-investigator",
    "north-admin",
    "north-reviewer",
    "north-approver",
]


def upgrade():
    db = op.get_bind()
    for index, name in enumerate(accounts):
        tenant, role = name.split("-")
        subject = f"b9351fe0-96ee-412c-b575-0b3fa012141{index}"
        db.execute(
            sa.text("""WITH u AS (
            INSERT INTO users(tenant,subject) VALUES (:tenant,:sub) RETURNING tenant,id)
            INSERT INTO memberships(tenant,user_id,role) SELECT tenant,id,:role FROM u"""),
            dict(tenant=tenant, sub=subject, role=role),
        )
    op.execute("""
    CREATE TABLE access_log(
      tenant text REFERENCES tenants, id uuid DEFAULT gen_random_uuid(), subject text NOT NULL,
      action text NOT NULL, case_id text, outcome text NOT NULL CHECK(outcome IN ('allow','deny','unavailable')),
      at timestamptz DEFAULT now(), PRIMARY KEY(tenant,id));
    CREATE TABLE delegations(
      tenant text, case_id text NOT NULL, id uuid DEFAULT gen_random_uuid(),
      subject text NOT NULL, roles text[] NOT NULL, run_id uuid,
      expires_at timestamptz NOT NULL DEFAULT now()+interval '30 minutes',
      PRIMARY KEY(tenant,id),FOREIGN KEY(tenant,case_id) REFERENCES incidents,
      FOREIGN KEY(tenant,subject) REFERENCES users(tenant,subject));
    """)
    for table in ("access_log", "delegations"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY isolation ON {table}
            USING (current_user::text='clientops_' || tenant)
            WITH CHECK (current_user::text='clientops_' || tenant)""")
    op.execute("""GRANT SELECT,INSERT ON access_log TO clientops_north,clientops_south;
        GRANT SELECT,INSERT(tenant,case_id,subject,roles),UPDATE(run_id)
        ON delegations TO clientops_north,clientops_south""")


def downgrade():
    op.execute("DROP TABLE delegations,access_log")
    for index, name in enumerate(accounts):
        tenant, role = name.split("-")
        params = dict(t=tenant, sub=f"b9351fe0-96ee-412c-b575-0b3fa012141{index}", r=role)
        db = op.get_bind()
        db.execute(
            sa.text("""DELETE FROM memberships WHERE tenant=:t AND role=:r AND user_id IN
          (SELECT id FROM users WHERE tenant=:t AND subject=:sub)"""),
            params,
        )
        db.execute(sa.text("DELETE FROM users WHERE tenant=:t AND subject=:sub"), params)
