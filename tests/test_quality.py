"""Regression checks for report integrity, missing evidence and blocking conditions."""

import json
from unittest import TestCase
from unittest.mock import patch

from clientops.dynamic_fix import Unsupported, encoded, propose
from clientops.quality import compare, eligible, measurements, perf, static_issues


def sample():
    return dict(
        groups=dict(
            unit=[2, 2, 0], contract=[1, 1, 0], integration=[1, 1, 0], regression=[1, 1, 0]
        ),
        lines=4,
        covered=4,
        edited=True,
        ns=200,
        ok=True,
    )


class QA(TestCase):
    def decision(self, metrics, code="def total(a,b): return a+b", image="local"):
        before, after = sample(), metrics
        before["groups"]["regression"] = [0, 0, 0]
        before["groups"]["unit"] = [2, 0, 0]
        before["ok"] = False
        original = dict(image="local", status="tests_failed", metrics=before)
        fixed = dict(image=image, status="passed", metrics=after)
        return compare(
            "digest", "def total(a,b): return a-b", code, "", original, original, fixed, fixed
        )

    def test_report_binding(self):
        qa = self.decision(sample())
        self.assertTrue(eligible(qa, "digest"))
        self.assertFalse(eligible(qa, "other"))
        self.assertFalse(eligible(None, "digest"))
        self.assertFalse(eligible(dict(qa, version=24), "digest"))
        qa["checks"].pop()
        self.assertFalse(eligible(qa, "digest"))

    def test_missing_or_altered_telemetry(self):
        for data in [
            None,
            dict(sample(), edited=False),
            dict(sample(), covered=2),
            dict(sample(), ns=9000),
        ]:
            self.assertFalse(eligible(self.decision(data), "digest"))
        self.assertFalse(eligible(self.decision(sample(), image="different"), "digest"))
        for group in ("contract", "integration", "unit", "regression"):
            data = sample()
            data["groups"][group] = [1, 0, 1]
            self.assertFalse(eligible(self.decision(data), "digest"))

    def test_numeric_output_only(self):
        self.assertEqual(measurements(json.dumps(sample())), sample())
        for data in [
            dict(sample(), covered=20),
            dict(sample(), ns=-1),
            dict(sample(), text="raw"),
            dict(sample(), groups={}),
            dict(sample(), ok="yes"),
        ]:
            self.assertIsNone(measurements(json.dumps(data)))
        self.assertIsNone(measurements("untrusted output"))

    def test_time_budget(self):
        self.assertEqual(perf(50, 5000)["status"], "passed")
        self.assertEqual(perf(2000, 6001)["status"], "failed")
        self.assertEqual(perf(2000, 5999)["status"], "passed")

    def test_static_analysis(self):
        self.assertEqual(static_issues("assert (1,2)\ny=number//0"), 2)
        self.assertFalse(eligible(self.decision(sample(), "x=1//0"), "digest"))

    def test_secret_preflight(self):
        with (
            patch("clientops.dynamic_fix.generate") as model,
            patch("clientops.dynamic_fix.execute") as runner,
        ):
            with self.assertRaises(Unsupported) as raised:
                propose("sum_items", {}, {"example.py": encoded('api_key="' + ("x" * 30) + '"')})
            self.assertNotIn("x" * 30, str(raised.exception))
            self.assertIn("Secret scan", str(raised.exception))
            model.assert_not_called()
            runner.assert_not_called()
