"""Track personal read state and enqueue new events atomically."""

from alembic import op

revision = "019"
down_revision = "018"


def upgrade():
    op.execute("""
    CREATE INDEX event_feed ON events(tenant,seq DESC);
    CREATE TABLE notice_reads(tenant text,subject text,seq bigint,PRIMARY KEY(tenant,subject,seq));
    CREATE TABLE notice_queue(tenant text,case_id text,seq bigint,channel text,
        attempts int DEFAULT 0, due timestamptz DEFAULT now(), delivered timestamptz,
        PRIMARY KEY(tenant,seq,channel), FOREIGN KEY(tenant,case_id,seq) REFERENCES events);
    CREATE INDEX notice_due ON notice_queue(tenant,due) WHERE delivered IS NULL AND attempts<5;
    CREATE FUNCTION queue_notice() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        INSERT INTO notice_queue(tenant,case_id,seq,channel) VALUES
        (NEW.tenant,NEW.case_id,NEW.seq,'email'),(NEW.tenant,NEW.case_id,NEW.seq,'webhook');
        RETURN NEW;
    END $$;
    CREATE TRIGGER enqueue_notice AFTER INSERT ON events FOR EACH ROW EXECUTE FUNCTION queue_notice();
    """)
    for table in ("notice_reads", "notice_queue"):
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
        CREATE POLICY isolation ON {table} TO clientops_north,clientops_south
          USING(current_user::text='clientops_'||tenant);
        CREATE POLICY workspace_scope ON {table} TO clientops_workspace
          USING(tenant ~ '^org_[0-9a-f]{{32}}$' AND tenant=current_setting('clientops.tenant',true));
        GRANT SELECT,INSERT ON {table} TO clientops_north,clientops_south,clientops_workspace;
        """)
    op.execute(
        "GRANT UPDATE(attempts,due,delivered) ON notice_queue TO clientops_north,clientops_south,clientops_workspace"
    )


def downgrade():
    op.execute("""
    DROP TRIGGER enqueue_notice ON events;
    DROP FUNCTION queue_notice();
    DROP TABLE notice_reads,notice_queue;
    DROP INDEX event_feed;
    """)
