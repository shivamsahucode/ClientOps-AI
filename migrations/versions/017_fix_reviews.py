"""Local fix comparisons and human decisions. No publication privileges."""

from alembic import op

revision = "017"
down_revision = "016"


def upgrade():
    op.execute("""
    CREATE TABLE fix_reviews (
      tenant text, service_id uuid, repository text, id uuid DEFAULT gen_random_uuid(),
      case_id text NOT NULL, revision text NOT NULL, requested_by text NOT NULL,
      report jsonb NOT NULL, created_at timestamptz DEFAULT now(),
      decision jsonb, PRIMARY KEY(tenant,id),
      FOREIGN KEY(tenant,service_id,repository) REFERENCES code_indexes ON DELETE CASCADE,
      FOREIGN KEY(tenant,case_id) REFERENCES incidents);
    CREATE INDEX fix_queue ON fix_reviews(tenant,service_id,repository,revision,created_at DESC);
    ALTER TABLE fix_reviews ENABLE ROW LEVEL SECURITY;
    ALTER TABLE fix_reviews FORCE ROW LEVEL SECURITY;
    CREATE POLICY isolation ON fix_reviews TO clientops_north,clientops_south
      USING(current_user::text='clientops_'||tenant);
    CREATE POLICY workspace_scope ON fix_reviews TO clientops_workspace
      USING(tenant ~ '^org_[0-9a-f]{32}$' AND tenant=current_setting('clientops.tenant',true));
    GRANT SELECT,INSERT,UPDATE(decision) ON fix_reviews TO clientops_north,clientops_workspace;
    GRANT SELECT ON fix_reviews TO clientops_south;
    """)


def downgrade():
    op.execute("DROP TABLE fix_reviews")
