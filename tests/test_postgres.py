import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

import test_clientops as base
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from clientops.api import build
from clientops.postgres import PostgresStore
from clientops.runtime import agents_at
from clientops.workflow import AgentClient


@unittest.skipUnless(
    os.getenv("CLIENTOPS_TEST_POSTGRES") == "1", "requires a migrated demo database"
)
class PostgresIntegration(base.Integration):
    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        cls.store = PostgresStore()
        stack.callback(cls.store.close)
        cls.configs = stack.enter_context(agents_at(18210))
        cls.http = stack.enter_context(
            TestClient(
                build(
                    cls.store,
                    AgentClient(cls.configs),
                    {"north": "unit-test-north", "south": "unit-test-south"},
                )
            )
        )

    def test_audit_events_append_only(self):
        case = self.create()
        for statement in ("UPDATE events SET stage='rewritten'", "DELETE FROM events"):
            with self.assertRaises(ProgrammingError) as error, self.store.connection("north") as db:
                db.execute(text(statement + " WHERE case_id=:c"), dict(c=case))
            self.assertEqual(error.exception.orig.sqlstate, "42501")

    def test_concurrent_tenants(self):
        def investigate(headers):
            case = self.http.post(
                "/incidents", headers=headers, json={"scenario": "release", "ticket": "test"}
            ).json()["id"]
            response = self.http.post(f"/incidents/{case}/investigate", headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            return case

        with ThreadPoolExecutor(2) as pool:
            north, south = pool.map(investigate, [base.NORTH, base.SOUTH])
        for tenant, own, other, headers in (
            ("north", north, south, base.NORTH),
            ("south", south, north, base.SOUTH),
        ):
            page = self.http.get("/incidents?limit=1", headers=headers).json()
            self.assertEqual([r["id"] for r in page], [own])
            with self.store.connection(tenant) as db:
                for table, count in (
                    ("incidents", 1),
                    ("investigations", 1),
                    ("events", 6),
                    ("evidence", 3),
                    ("hypotheses", 2),
                    ("agent_runs", 4),
                ):
                    col = "id" if table == "incidents" else "case_id"
                    rows = db.execute(
                        text(f"SELECT {col} FROM {table} WHERE {col} IN (:a,:b)"),
                        dict(a=own, b=other),
                    )
                    self.assertEqual(rows.scalars().all(), [own] * count)
                self.assertEqual(
                    db.execute(
                        text("UPDATE incidents SET status='failed' WHERE id=:id"), dict(id=other)
                    ).rowcount,
                    0,
                )

    def test_agent_failure(self):
        case = self.create()
        self.store.transition("north", case, "new", "running", "started")
        with self.assertRaises(TimeoutError), self.store.agent_run("north", case, "critic"):
            raise TimeoutError()
        self.store.transition("north", case, "running", "failed", "failure")
        with self.store.connection("north") as db:
            self.assertEqual(
                db.execute(
                    text(
                        "SELECT agent,status,finished_at IS NOT NULL FROM agent_runs WHERE case_id=:c"
                    ),
                    dict(c=case),
                ).one(),
                ("critic", "failed", True),
            )

    def test_reject_forged_tenant(self):
        with self.assertRaises(ProgrammingError) as error, self.store.connection("south") as db:
            db.execute(
                text("""INSERT INTO incidents(tenant,id,ticket,scenario,status)
                VALUES ('north',gen_random_uuid()::text,'test','thin','new')""")
            )
        self.assertEqual(error.exception.orig.sqlstate, "42501")

    def test_retry_history(self):
        case = self.create()
        for before in ["new", "failed"]:
            self.assertTrue(self.store.transition("north", case, before, "running", "started"))
            self.assertFalse(self.store.transition("north", case, before, "running", "started"))
            self.assertTrue(self.store.transition("north", case, "running", "failed", "failure"))
        with self.store.connection("north") as db:
            self.assertEqual(
                db.scalar(
                    text(
                        "SELECT count(*) FROM investigations WHERE case_id=:id AND finished_at IS NOT NULL"
                    ),
                    dict(id=case),
                ),
                2,
            )
