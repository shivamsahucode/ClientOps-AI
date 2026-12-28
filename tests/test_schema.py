import os
import unittest
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from clientops.dbconfig import engine


@unittest.skipUnless(os.getenv("CLIENTOPS_TEST_POSTGRES") == "1", "requires migrated demo database")
class SchemaTests(unittest.TestCase):
    def test_roles_and_links(self):
        owner = engine("owner")
        self.addCleanup(owner.dispose)
        with owner.connect() as db:
            # Roll back the synthetic fixtures when this connection closes.
            c = uuid4().hex
            db.execute(
                text(
                    "INSERT INTO incidents(tenant,id,ticket,scenario,status) VALUES ('north',:c,'demo','thin','reviewed')"
                ),
                dict(c=c),
            )
            r = db.scalar(
                text(
                    "INSERT INTO investigations(tenant,case_id,status) VALUES ('north',:c,'reviewed') RETURNING run_id"
                ),
                dict(c=c),
            )
            p = dict(c=c, r=r)
            p["patch"] = db.scalar(
                text("""INSERT INTO patches(tenant,case_id,run_id,repository,base_revision,artifact_ref,digest)
                VALUES ('north',:c,:r,'repo','abc','test','digest') RETURNING id"""),
                p,
            )
            p["uid"] = db.scalar(
                text("INSERT INTO users(tenant,subject) VALUES ('north',:c) RETURNING id"), p
            )
            db.execute(
                text("INSERT INTO integrations(tenant,provider,name) VALUES ('north','demo',:c)"), p
            )
            db.execute(text("INSERT INTO memberships VALUES ('north',:uid,'auditor')"), p)
            approval = text(
                "INSERT INTO approvals(tenant,case_id,run_id,patch_id,user_id,action,decision) VALUES ('north',:c,:r,:patch,:uid,'draft_pr','approved')"
            )
            with self.assertRaises(IntegrityError), db.begin_nested():
                db.execute(approval, p)
            with self.assertRaises(IntegrityError), db.begin_nested():
                db.execute(text("INSERT INTO memberships VALUES ('south',:uid,'approver')"), p)
            db.execute(text("INSERT INTO memberships VALUES ('north',:uid,'approver')"), p)
            db.execute(approval, p)
            db.execute(text("SET LOCAL ROLE clientops_south"))
            for table in ("users", "memberships", "integrations", "patches", "approvals"):
                self.assertEqual(
                    db.scalar(text(f"SELECT count(*) FROM {table} WHERE tenant='north'")), 0
                )
            db.execute(text("SET LOCAL ROLE clientops_north"))
            self.assertEqual(
                db.scalar(text("SELECT count(*) FROM approvals WHERE case_id=:c"), p), 1
            )
            with self.assertRaises(ProgrammingError), db.begin_nested():
                db.execute(text("INSERT INTO memberships VALUES ('north',:uid,'admin')"), p)
