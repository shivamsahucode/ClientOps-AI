"""Workspace review roles, immutable approval records and scoped draft receipts."""

from alembic import op

revision = "008"
down_revision = "007"


def upgrade():
    op.execute("""
    ALTER TABLE workspace_members DROP CONSTRAINT workspace_members_role_check,
        ADD CONSTRAINT workspace_members_role_check CHECK (
            role IN ('support','investigator','admin','auditor','disabled') OR
            (tenant ~ '^org_[0-9a-f]{32}$' AND role IN ('reviewer','approver')));
    CREATE POLICY workspace_scope ON draft_receipts TO clientops_workspace
        USING (tenant ~ '^org_[0-9a-f]{32}$' AND tenant=current_setting('clientops.tenant',true));
    GRANT SELECT,INSERT ON draft_receipts TO clientops_workspace;
    GRANT INSERT(tenant,case_id,run_id,repository,base_revision,artifact_ref,digest,verification)
        ON patches TO clientops_workspace;
    GRANT INSERT(tenant,case_id,run_id,patch_id,user_id,action,decision,binding,note)
        ON approvals TO clientops_workspace;
    GRANT INSERT(tenant,user_id,role) ON memberships TO clientops_workspace;
    CREATE POLICY approval_history ON memberships AS RESTRICTIVE FOR INSERT TO clientops_workspace
        WITH CHECK (role='approver' AND EXISTS (
            SELECT FROM users u JOIN workspace_members w USING(tenant,subject)
            WHERE u.tenant=memberships.tenant AND u.id=memberships.user_id AND w.role='approver'));
    """)


def downgrade():
    op.execute("""
    DO $$ BEGIN IF EXISTS(SELECT FROM patches WHERE tenant ~ '^org_') THEN
        RAISE EXCEPTION 'Preserve workspace review history before downgrade'; END IF; END $$;
    DROP POLICY approval_history ON memberships;
    REVOKE INSERT(tenant,user_id,role) ON memberships FROM clientops_workspace;
    REVOKE INSERT(tenant,case_id,run_id,patch_id,user_id,action,decision,binding,note)
        ON approvals FROM clientops_workspace;
    REVOKE INSERT(tenant,case_id,run_id,repository,base_revision,artifact_ref,digest,verification)
        ON patches FROM clientops_workspace;
    REVOKE SELECT,INSERT ON draft_receipts FROM clientops_workspace;
    DROP POLICY workspace_scope ON draft_receipts;
    ALTER TABLE workspace_members DROP CONSTRAINT workspace_members_role_check,
        ADD CONSTRAINT workspace_members_role_check CHECK (
            role IN ('support','investigator','admin','auditor','disabled'));
    """)
