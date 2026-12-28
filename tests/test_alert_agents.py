from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch

from clientops.alert_agents import now, review, visible
from clientops.knowledge import Answer


class ReportTests(TestCase):
    def test_guardrails(self):
        with patch(
            "clientops.knowledge.generate", return_value=Answer(answer="Guess", citations=[2])
        ) as model:
            self.assertEqual(review({}, [])["status"], "insufficient")
            model.assert_not_called()
            sources = [
                dict(title="Trace", passage="service"),
                dict(title="Baseline", passage="count"),
            ]
            report = review({}, sources)
            self.assertEqual(report["fallback"], "insufficient")
            self.assertNotIn("suggestion", report)

    def test_independent_citations(self):
        report = dict(facts=dict(service="billing", codes=[503]))
        sources = [dict(title=t, passage=t) for t in ("Trace", "Guide", "Other")]
        with patch(
            "clientops.knowledge.generate",
            side_effect=[
                Answer(answer="billing 503", citations=[1]),
                Answer(answer="Check logs [2]", citations=[2]),
            ],
        ) as model:
            result = review(report, sources)
        self.assertEqual([s["number"] for s in result["references"]], [1, 3])
        self.assertIn("Check logs [3]", result["suggestion"])
        self.assertEqual(model.call_args_list[0].args[1], sources[:1])
        self.assertEqual(model.call_args_list[1].args[1], sources[1:])

    def test_expired_and_stale(self):
        seen = now()
        row = dict(
            last_seen=seen,
            resolved_at=None,
            ai_job=dict(
                started=(seen - timedelta(minutes=9)).isoformat(),
                status="running",
                seen=seen.isoformat(),
            ),
        )
        self.assertEqual(visible(row)["status"], "expired")
        row["last_seen"] = now() + timedelta(seconds=1)
        self.assertEqual(visible(row)["status"], "stale")
