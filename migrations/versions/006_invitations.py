"""Verified-email support invitations."""

from alembic import op

revision = "006"
down_revision = "005"


def upgrade():
    op.execute("""
    CREATE TABLE team_invites(
        tenant text NOT NULL REFERENCES tenants,
        digest text NOT NULL,
        email_digest text NOT NULL,
        inviter text NOT NULL,
        expires_at timestamptz NOT NULL DEFAULT now()+interval '24 hours',
        subject text,
        accepted_at timestamptz,
        PRIMARY KEY(tenant,digest),
        UNIQUE(tenant,subject),
        CHECK ((subject IS NULL) = (accepted_at IS NULL))
    );
    ALTER TABLE team_invites ENABLE ROW LEVEL SECURITY;
    ALTER TABLE team_invites FORCE ROW LEVEL SECURITY;
    CREATE POLICY isolation ON team_invites
      USING (current_user::text='clientops_'||tenant)
      WITH CHECK (current_user::text='clientops_'||tenant);
    GRANT SELECT, INSERT(tenant,digest,email_digest,inviter), UPDATE(subject,accepted_at)
      ON team_invites TO clientops_north, clientops_south;
    """)


def downgrade():
    op.execute("DROP TABLE team_invites")
