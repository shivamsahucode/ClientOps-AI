"""Real Temporal integration tests. Each test owns a unique task queue."""

import asyncio
import os
import subprocess
import sys
import time
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from temporalio import activity
from test_access import ORIGIN, login

from clientops.access import Access
from clientops.api import build
from clientops.postgres import PostgresStore
from clientops.runtime import agents_at
from clientops.worker import serve
from clientops.workflow import AgentClient


class Faults(AgentClient):
    async def call(self, role, data):
        if role == "critic" and sys.argv[2] == "pause":
            await asyncio.sleep(180)
        if role == "diagnostics" and (
            sys.argv[2] == "fail" or (sys.argv[2] == "pause" and activity.info().attempt == 1)
        ):
            raise TimeoutError("Injected transient failure")
        return await super().call(role, data)


@unittest.skipUnless(
    os.getenv("CLIENTOPS_TEST_TEMPORAL") == "1", "requires Temporal and PostgreSQL"
)
class Recovery(unittest.TestCase):
    def setUp(self):
        self.queue = "test-" + uuid4().hex
        self.store = PostgresStore()
        self.addCleanup(self.store.close)
        self.addCleanup(self.stop)
        self.worker = None
        self.headers = {"Origin": ORIGIN}
        self.api()
        self.case = self.http.post(
            "/incidents", json={"ticket": "test", "scenario": "dependency"}
        ).json()["id"]
        self.path = "/incidents/" + self.case

    def api(self):
        self.http = self.enterContext(
            TestClient(
                build(
                    self.store,
                    None,
                    {},
                    security=Access(self.store),
                    temporal=True,
                    queue=self.queue,
                ),
                headers=self.headers,
                base_url=ORIGIN,
            )
        )

        self.assertEqual(login(self.http, "north-investigator").status_code, 303)

    def start(self, mode):
        self.worker = subprocess.Popen(
            [sys.executable, "-m", "test_temporal", self.queue, mode],
            env=dict(os.environ, PYTHONPATH=os.path.abspath("tests")),
            stderr=subprocess.DEVNULL,
        )

    def stop(self):
        if self.worker:
            self.worker.kill()
            self.worker.wait(timeout=10)
            self.worker = None

    def wait(self, condition):
        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            self.assertIsNone(self.worker.poll(), "Worker exited")
            doc = self.http.get(self.path).json()
            if condition(doc):
                return doc
            time.sleep(0.3)
        self.fail(str(doc["timeline"]))

    def executions(self):
        with self.store.connection("north") as db:
            return db.execute(
                text("SELECT agent,status FROM agent_runs WHERE case_id=:c"), {"c": self.case}
            ).all()

    @unittest.skipUnless(os.getenv("CLIENTOPS_TEST_COMMERCE") == "1", "requires live commerce")
    def test_live_mcp(self):
        import httpx

        from clientops.dbconfig import credential, setting

        with httpx.Client(trust_env=False) as client:
            res = client.post(
                "http://127.0.0.1:" + setting("COMMERCE_PORT", "19000") + "/checkout",
                headers={"Authorization": "Bearer " + credential("COMMERCE_NORTH_KEY")},
                json={"version": "v18", "fault": "INC-001"},
            )
        self.assertEqual(res.status_code, 500)
        trace = res.json()["trace_id"]
        self.case = self.http.post(
            "/incidents", json={"ticket": "Shipping?", "scenario": "live:" + trace}
        ).json()["id"]
        self.path = "/incidents/" + self.case
        self.assertEqual(self.http.post(self.path + "/investigate").status_code, 202)
        self.start("normal")
        doc = self.wait(lambda d: d["status"] in ("reviewed", "failed"))
        self.assertEqual(doc["status"], "reviewed")
        result = doc["result"]
        self.assertEqual(result["review"]["verdict"], "checkout_failure")
        self.assertIn("region", result["review"]["reason"])
        self.assertTrue(all(trace in r["id"] for r in result["evidence"]))
        self.assertTrue({"metric", "config", "trace"} <= {r["signal"] for r in result["evidence"]})

    def test_crash_replay(self):
        first = self.http.post(self.path + "/investigate")
        self.assertEqual(first.status_code, 202)
        self.assertEqual(first.json(), self.http.post(self.path + "/investigate").json())
        self.start("pause")
        self.wait(lambda _: ("critic", "running") in self.executions())
        self.assertIn(("diagnostics", "failed"), self.executions())
        self.stop()
        self.http.close()
        self.api()
        self.start("normal")
        doc = self.wait(lambda d: d["status"] == "reviewed")
        self.assertEqual(doc["run_id"], first.json()["run_id"])
        self.assertEqual(doc["result"]["review"]["verdict"], "shared_dependency")
        self.assertEqual(len(doc["timeline"]), 6)
        rows = self.executions()
        self.assertEqual(rows.count(("diagnostics", "succeeded")), 1)
        self.assertEqual(rows.count(("changes", "succeeded")), 1)
        self.assertIn(("critic", "cancelled"), rows)
        self.assertEqual(rows.count(("critic", "succeeded")), 1)
        self.assertTrue(
            self.store.transition(
                "north",
                self.case,
                "running",
                "reviewed",
                "investigation_reviewed",
                doc["result"],
                run_id=doc["run_id"],
            )
        )
        self.assertEqual(self.http.post(self.path + "/investigate").json(), doc)

    def test_cancel(self):
        self.start("pause")
        self.http.post(self.path + "/investigate")
        self.wait(lambda _: ("critic", "running") in self.executions())
        self.assertEqual(login(self.http, "south-investigator").status_code, 303)
        self.assertEqual(self.http.post(self.path + "/cancel").status_code, 404)
        self.assertEqual(login(self.http, "north-investigator").status_code, 303)
        self.assertEqual(self.http.post(self.path + "/cancel").status_code, 202)
        doc = self.wait(lambda d: d["status"] == "failed")
        self.assertEqual(doc["timeline"][-1]["stage"], "investigation_cancelled")

    def test_retry_limit(self):
        self.start("fail")
        self.http.post(self.path + "/investigate")
        self.wait(lambda d: d["status"] == "failed")
        self.assertEqual(self.executions().count(("diagnostics", "failed")), 3)


if __name__ == "__main__":
    with agents_at(18420, secure=True) as configs:
        asyncio.run(serve(Faults(configs), sys.argv[1]))
