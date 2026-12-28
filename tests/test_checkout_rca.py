from pathlib import Path
from unittest import TestCase

from clientops.diagnosis import analyze
from clientops.telemetry import decode


class CheckoutAnalysis(TestCase):
    def setUp(self):
        raw = (Path(__file__).resolve().parents[1] / "examples/checkout-rca.json").read_bytes()
        self.rows = [
            dict(service=name, trace_id=trace, signal="traces", failed=failed, detail=detail)
            for name, trace, failed, detail in decode(raw, "traces", "application/json", "")
        ]

    def test_chain(self):
        result = analyze(self.rows[::-1], True)["root_cause"]
        self.assertEqual(
            [s["observation"] for s in result["steps"]],
            [
                "Checkout failed",
                "Payment API returned HTTP 500",
                "Database connection timed out",
                "Connection pool exhausted (10/10 in use)",
                "Deployment 10 min earlier reduced the pool limit from 40 to 10",
            ],
        )
        self.assertIn("deployment", result["probable"])

    def test_limits(self):
        data = self.rows[-1]["detail"]
        for change in (
            dict(previous_pool_limit=5),
            dict(deployed_ns=1),
            dict(deployed_ns=int(data["time_ns"]) + 1),
        ):
            row = dict(self.rows[-1], detail={**data, **change})
            self.assertEqual(
                analyze([row], True)["root_cause"]["probable"], "Connection pool exhaustion"
            )
        del data["pool_in_use"]
        self.assertIsNone(analyze(self.rows, True)["root_cause"]["probable"])

    def test_ambiguous(self):
        self.assertIsNone(analyze(self.rows, False)["root_cause"])
        self.assertIsNone(analyze(self.rows, True, True)["root_cause"])
        leaf = self.rows[-1]
        self.rows.append(dict(leaf, detail=dict(leaf["detail"], span="sibling")))
        self.assertIsNone(analyze(self.rows, True)["root_cause"])

    def contextualize(self, signals):
        from datetime import datetime, timezone

        from clientops.correlation import correlate

        report = analyze(self.rows, True)
        alert = dict(last_seen=datetime.now(timezone.utc), service="checkout")
        context = correlate(report, self.rows, alert, "payment", {}, [], signals)
        return report, context

    def test_conflicting_release(self):
        self.rows[-1]["detail"]["commit"] = "a" * 40
        signal = dict(repository="demo/payment", commit="b" * 40, time_ns=1799999999000000000)
        report, context = self.contextualize([signal])
        self.assertIsNone(report["root_cause"]["probable"])
        self.assertIn("differs", context["warnings"][0])
        self.assertNotIn("Possible release regression", [h["title"] for h in context["hypotheses"]])

    def test_timeline_and_boundaries(self):
        signals = [
            dict(name="system.cpu.utilization", value=0.98, time_ns=stamp)
            for stamp in [1799999600000000000, 1800000001000000000]
        ]
        _, context = self.contextualize(signals)
        times = [e["at"] for e in context["timeline"]]
        self.assertEqual(times, sorted(times))
        self.assertEqual(context["edges"], [("checkout", "payment")])
        self.assertNotIn(
            "Possible resource saturation", [h["title"] for h in context["hypotheses"]]
        )
        self.assertGreaterEqual(len(context["hypotheses"]), 2)

    def test_not_full(self):
        self.rows[-1]["detail"]["pool_in_use"] = 0
        report, context = self.contextualize([])
        self.assertIsNone(report["root_cause"]["probable"])
        self.assertIn("unconfirmed", context["warnings"][0])
