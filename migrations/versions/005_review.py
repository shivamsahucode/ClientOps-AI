"""Bind human decisions to the reviewed artifact and record draft receipts."""

from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute("""
    ALTER TABLE approvals ADD COLUMN binding jsonb, ADD COLUMN note text;
    CREATE UNIQUE INDEX one_bound_decision ON approvals(tenant,case_id,run_id,patch_id)
        WHERE binding IS NOT NULL;
    GRANT INSERT(tenant,case_id,run_id,patch_id,user_id,action,decision,binding,note)
        ON approvals TO clientops_north;
    CREATE TABLE draft_receipts(
        tenant text,case_id text,run_id uuid,patch_id uuid,user_id uuid,
        action text NOT NULL DEFAULT 'draft_pr' CHECK(action='draft_pr'),
        head_sha text NOT NULL, pr_number bigint NOT NULL CHECK(pr_number>0),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(tenant,case_id,run_id,patch_id),
        FOREIGN KEY(tenant,case_id,run_id,patch_id,user_id,action) REFERENCES approvals
    );
    ALTER TABLE draft_receipts ENABLE ROW LEVEL SECURITY;
    ALTER TABLE draft_receipts FORCE ROW LEVEL SECURITY;
    CREATE POLICY isolation ON draft_receipts USING (current_user::text='clientops_' || tenant)
        WITH CHECK (current_user::text='clientops_' || tenant);
    GRANT SELECT,INSERT ON draft_receipts TO clientops_north;
    GRANT SELECT ON draft_receipts TO clientops_south;
    """)


def downgrade():
    op.execute("""
    DROP TABLE draft_receipts;
    REVOKE INSERT(tenant,case_id,run_id,patch_id,user_id,action,decision,binding,note)
        ON approvals FROM clientops_north;
    DROP INDEX one_bound_decision;
    ALTER TABLE approvals DROP COLUMN note,DROP COLUMN binding;
    """)
