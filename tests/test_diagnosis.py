from unittest import TestCase

from clientops.diagnosis import analyze


def span(name, parent=None, failed=True):
    return dict(
        service=name,
        signal="traces",
        trace_id="request",
        failed=failed,
        detail=dict(span=name, parent=parent, http=503 if failed else 200),
    )


class Diagnosis(TestCase):
    def test_downstream(self):
        rows = [
            span("gateway"),
            span("proxy", "gateway", False),
            span("db", "proxy"),
            span("db", "proxy"),
        ]
        report = analyze(rows, True)
        self.assertEqual(report["candidate"], "db")
        self.assertEqual(report["failed"], 2)
        self.assertEqual(report["services"][0]["codes"], [503])
        self.assertIsNone(analyze(rows, False)["candidate"])
        self.assertIsNone(analyze(rows, True, True)["candidate"])

    def test_abstain(self):
        for rows in [
            [],
            [span("a"), span("b")],
            [span("a", "b"), span("b", "a"), span("c")],
            [span("a"), span("a", failed=False)],
            [span("a", failed=False)],
        ]:
            self.assertIsNone(analyze(rows, True)["candidate"])
