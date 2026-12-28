"""Append-only tenant feedback and prompt-specific evaluations."""

from alembic import op

revision = "020"
down_revision = "019"


def upgrade():
    op.execute("""
    CREATE TABLE incident_feedback(
       tenant text, id uuid DEFAULT gen_random_uuid(), case_id text NOT NULL,
       subject text NOT NULL, snapshot jsonb NOT NULL, expected text NOT NULL,
       explanation text NOT NULL, solution text NOT NULL, reference text NOT NULL,
       reused uuid, at timestamptz DEFAULT clock_timestamp() NOT NULL,
       PRIMARY KEY(tenant,id), FOREIGN KEY(tenant,case_id) REFERENCES incidents,
       FOREIGN KEY(tenant,reused) REFERENCES incident_feedback);
    CREATE INDEX feedback_history ON incident_feedback(tenant,case_id,at DESC);
    CREATE TABLE feedback_scores(
       tenant text, feedback uuid, model text, prompt text, prediction text NOT NULL,
       at timestamptz DEFAULT now(), PRIMARY KEY(tenant,feedback,model,prompt),
       FOREIGN KEY(tenant,feedback) REFERENCES incident_feedback);
    """)
    for table in ("incident_feedback", "feedback_scores"):
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
        CREATE POLICY isolation ON {table} TO clientops_north,clientops_south
          USING(current_user::text='clientops_'||tenant);
        CREATE POLICY workspace_scope ON {table} TO clientops_workspace
          USING(tenant ~ '^org_[0-9a-f]{{32}}$' AND tenant=current_setting('clientops.tenant',true));
        GRANT SELECT,INSERT ON {table} TO clientops_north,clientops_south,clientops_workspace;
        """)


def downgrade():
    op.execute("DROP TABLE feedback_scores,incident_feedback")
