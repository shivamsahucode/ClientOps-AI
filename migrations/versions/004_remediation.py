"""Store a verified candidate per reviewed run under existing tenant policies."""

from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute("""ALTER TABLE patches ADD COLUMN verification jsonb;
    CREATE UNIQUE INDEX one_candidate_per_run ON patches(tenant,case_id,run_id)
      WHERE verification IS NOT NULL;
    GRANT INSERT(tenant,case_id,run_id,repository,base_revision,artifact_ref,digest,verification)
      ON patches TO clientops_north""")


def downgrade():
    op.execute("""REVOKE INSERT(tenant,case_id,run_id,repository,base_revision,artifact_ref,digest,verification)
      ON patches FROM clientops_north;
    DROP INDEX one_candidate_per_run;
    ALTER TABLE patches DROP COLUMN verification""")
