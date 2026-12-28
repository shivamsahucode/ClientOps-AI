"""Workspace reference documents and full-text passages."""

from alembic import op

revision = "013"
down_revision = "012"


def upgrade():
    op.execute("""
    CREATE TABLE knowledge_docs(
      tenant text, id uuid, title text NOT NULL, body text NOT NULL,
      updated_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(tenant,id));
    CREATE INDEX knowledge_updated ON knowledge_docs(tenant,updated_at DESC);
    CREATE TABLE knowledge_chunks(
      tenant text, id uuid, part integer, passage text NOT NULL, terms tsvector NOT NULL,
      PRIMARY KEY(tenant,id,part),
      FOREIGN KEY(tenant,id) REFERENCES knowledge_docs ON DELETE CASCADE);
    CREATE INDEX knowledge_terms ON knowledge_chunks USING gin(terms);
    """)
    for table in ("knowledge_docs", "knowledge_chunks"):
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
        CREATE POLICY isolation ON {table} TO clientops_north,clientops_south
            USING(current_user::text='clientops_'||tenant);
        CREATE POLICY workspace_scope ON {table} TO clientops_workspace
            USING(tenant ~ '^org_[0-9a-f]{{32}}$' AND tenant=current_setting('clientops.tenant',true));
        GRANT SELECT,INSERT,UPDATE,DELETE ON {table} TO clientops_north,clientops_workspace;
        GRANT SELECT ON {table} TO clientops_south;
        """)


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT FROM knowledge_docs) THEN
      RAISE EXCEPTION 'Preserve knowledge documents before downgrade'; END IF; END $$;
      DROP TABLE knowledge_chunks,knowledge_docs""")
