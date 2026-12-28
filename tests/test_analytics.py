"""Read-only integration checks against the local PostgreSQL demo."""

import os
import unittest

from sqlalchemy import text

from clientops.analytics import REPORT
from clientops.dbconfig import engine


@unittest.skipUnless(os.getenv("CLIENTOPS_TEST_ANALYTICS") == "1", "requires local PostgreSQL")
class Analytics(unittest.TestCase):
    def pool(self, tenant):
        pool = engine(tenant)
        self.addCleanup(pool.dispose)
        return pool

    def test_totals(self):
        for tenant in ("north", "south"):
            with (
                self.pool(tenant)
                .connect()
                .execution_options(isolation_level="REPEATABLE READ") as db
            ):
                for days in (1, 7, 30, 90):
                    result = db.scalar(REPORT, dict(t=tenant, days=days))
                    volume = result["volume"]
                    params = dict(t=tenant, start=result["since"], end=result["until"])
                    count = db.scalar(
                        text("""SELECT count(*) FROM incidents WHERE tenant=:t
                       AND created_at>=cast(:start AS timestamptz) AND created_at<=cast(:end AS timestamptz)"""),
                        params,
                    )
                    self.assertEqual(volume["total"], count)
                    self.assertEqual(len(result["daily"]), days)
                    self.assertEqual(sum(d["total"] for d in result["daily"]), count)
                    self.assertEqual(
                        sum(d["resolved"] for d in result["daily"]), volume["resolved"]
                    )
                    self.assertLessEqual(volume["resolved"], count)
                    self.assertLessEqual(volume["abstained"], volume["ai"])
                    for field in ("approval", "accuracy", "patches"):
                        self.assertLessEqual(result[field]["hits"], result[field]["count"])
                    for service in result["services"]:
                        self.assertLessEqual(service["healthy"], service["traces"])
                    for team in result["teams"]:
                        self.assertLessEqual(team["resolved"], team["total"])
                    for item in result["recurring"]:
                        self.assertGreater(item["occurrences"], 1)

    def test_rls_and_empty(self):
        with self.pool("south").connect() as db:
            data = db.scalar(REPORT, dict(t="north", days=7))
            self.assertEqual(data["volume"]["total"], 0)
            self.assertIsNone(data["volume"]["mttr"])
            self.assertIsNone(data["runs"]["average"])
            self.assertEqual(data["accuracy"]["count"], 0)
            for key in ("services", "teams", "recurring"):
                self.assertEqual(data[key], [])
            self.assertEqual(len(data["daily"]), 7)

    def test_workflow_times_and_latest_feedback(self):
        with (
            self.pool("north").connect().execution_options(isolation_level="REPEATABLE READ") as db
        ):
            report = db.scalar(REPORT, dict(t="north", days=30))
            args = dict(start=report["since"], end=report["until"])
            cases = """SELECT id FROM incidents WHERE tenant='north' AND
            created_at BETWEEN CAST(:start AS timestamptz) AND CAST(:end AS timestamptz)"""
            count, average = db.execute(
                text(
                    """SELECT count(*),avg(extract(epoch FROM finished_at-started_at))
            FROM investigations WHERE status='reviewed' AND finished_at>=started_at AND case_id IN ("""
                    + cases
                    + ")"
                ),
                args,
            ).one()
            self.assertEqual(report["runs"]["count"], count)
            if count:
                self.assertAlmostEqual(report["runs"]["average"], float(average))
            latest = {}
            for case, label, prediction in db.execute(
                text(
                    """SELECT case_id,expected,snapshot->>'prediction'
            FROM incident_feedback WHERE case_id IN ("""
                    + cases
                    + ") ORDER BY at,id"
                ),
                args,
            ):
                latest[case] = label == prediction
            self.assertEqual(
                report["accuracy"], {"hits": sum(latest.values()), "count": len(latest)}
            )
            hits, total = db.execute(
                text(
                    """SELECT count(*) FILTER (WHERE choice='approved'), count(*)
              FROM (SELECT decision AS choice FROM approvals WHERE binding IS NOT NULL AND case_id IN ("""
                    + cases
                    + """)
              UNION ALL SELECT decision->>'decision' FROM fix_reviews WHERE case_id IN ("""
                    + cases
                    + """)) choices
              WHERE choice IN ('approved','rejected','revision_requested')"""
                ),
                args,
            ).one()
            self.assertEqual(report["approval"], dict(hits=hits, count=total))
