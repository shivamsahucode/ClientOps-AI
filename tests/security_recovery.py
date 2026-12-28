"""Exercise data maintenance only inside a fresh restored PostgreSQL database."""

import os
from secrets import token_urlsafe
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text

from clientops.maintenance import NEXT, backup, crypt, erase, restore, retain, rotate


def exercise(db):
    assert db.scalar(text("select current_database()")).startswith("clientops_restore_")
    tenant = "org_" + uuid4().hex
    subject = str(uuid4())
    args = dict(t=tenant, s=subject)
    db.execute(text("INSERT INTO tenants VALUES(:t)"), args)
    db.execute(text("INSERT INTO users(tenant,subject) VALUES(:t,'owner'),(:t,:s)"), args)
    db.execute(
        text("""INSERT INTO workspace_members(tenant,subject,role,owner)
      VALUES(:t,'owner','admin',true),(:t,:s,'support',false)"""),
        args,
    )
    db.execute(
        text("""INSERT INTO integrations(tenant,provider,name,enabled,sealed)
      VALUES(:t,'github','dashboard',true,:sealed)"""),
        dict(args, sealed=crypt(tenant, "github", data={"test": True})),
    )
    with patch.dict(os.environ, {NEXT: token_urlsafe(32)}):
        count = rotate(db)
        sealed = db.scalar(text("SELECT sealed FROM integrations WHERE tenant=:t"), args)
        assert crypt(tenant, "github", sealed=sealed, key_name=NEXT) == {"test": True}
    db.execute(
        text("""INSERT INTO team_invites(tenant,digest,email_digest,inviter,expires_at)
      VALUES(:t,'test','test','owner',now()-interval '10 days')"""),
        args,
    )
    assert retain(db) >= 1
    assert not db.scalar(text("SELECT count(*) FROM team_invites WHERE tenant=:t"), args)
    assert erase(db, tenant, subject) == 1
    assert not db.scalar(
        text("SELECT count(*) FROM workspace_members WHERE tenant=:t AND subject=:s"), args
    )
    assert erase(db, tenant) > 0
    assert not db.scalar(text("SELECT count(*) FROM tenants WHERE tenant=:t"), args)
    assert db.scalar(text("SELECT count(*) FROM tenants WHERE tenant='north'")) == 1
    print("Verified retention, isolated deletion and re-encryption of", count, "records")


if __name__ == "__main__":
    key = os.urandom(32)
    restore(backup(key), key, exercise=exercise)
