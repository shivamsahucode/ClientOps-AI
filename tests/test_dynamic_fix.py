from unittest import TestCase
from unittest.mock import patch

from clientops.code_index import analyze_file
from clientops.dynamic_fix import (
    Option,
    Proposal,
    Unsupported,
    encoded,
    expression,
    locate,
    propose,
)


class FixTests(TestCase):
    def setUp(self):
        source = "def sum_items(a,b):\n    return a - b\n"
        self.files = {"items.py": encoded(source)}
        self.index = {"items.py": analyze_file("Python", source)}
        self.issue = "sum_items should return the sum"
        self.plan = Proposal(
            arguments=[8, 3],
            expected=11,
            candidates=[
                Option(expression="a + b", explanation="Add both values."),
                Option(expression="b + a", explanation="Reverse the operands."),
            ],
        )

    def test_scope(self):
        self.assertEqual(locate(self.index, self.issue), ("items.py", "sum_items"))
        for path in (
            "tests.py",
            "vendor/items.py",
            "auth.py",
            "settings.py",
            "../items.py",
            "deploy.py",
        ):
            with self.assertRaises(Unsupported):
                locate({path: self.index["items.py"]}, self.issue)
        with self.assertRaises(Unsupported):
            locate({**self.index, "other.py": self.index["items.py"]}, self.issue)

    def test_restricted_expressions(self):
        for value in (
            "42",
            "a.__class__",
            "print(a)",
            "a ** b",
            "other + a",
            "[a]",
            "a or b",
            "a + 10000000",
            "'x' * a",
        ):
            with self.assertRaises(Unsupported):
                expression(value, {"a", "b"})
        self.assertEqual(expression("max(0,a-b)", {"a", "b"}), ("max(0, a - b)", True))

    def run_plan(self, results):
        with (
            patch("clientops.dynamic_fix.generate", return_value=self.plan),
            patch(
                "clientops.dynamic_fix.execute",
                side_effect=[
                    dict(
                        status=status,
                        image="local",
                        metrics=dict(
                            covered=2,
                            lines=2,
                            edited=True,
                            ns=100,
                            ok=status == "passed",
                            groups=dict(
                                unit=[1, 1, 0],
                                integration=[0, 0, 0],
                                contract=[0, 0, 0],
                                regression=[1, 1, 0],
                            ),
                        ),
                    )
                    for status in results
                ],
            ),
        ):
            return propose(self.issue, self.index, self.files)

    def test_comparison(self):
        unchanged = self.files.copy()
        report = self.run_plan(
            ["tests_failed", "passed", "passed", "passed", "passed", "tests_failed"]
        )
        self.assertEqual(report["status"], "pending")
        first, second = report["candidates"]
        self.assertTrue(first["verified"])
        self.assertFalse(second["verified"])
        self.assertNotEqual(first["digest"], second["digest"])
        self.assertIn("test_clientops_regression.py", first["diff"])
        self.assertEqual(self.files, unchanged)

    def test_unreproduced(self):
        for status in ["passed", "no_tests", "setup_failed", "timed_out"]:
            with self.assertRaises(Unsupported):
                self.run_plan([status])

    def test_duplicates(self):
        self.plan.candidates[1].expression = "a+b"
        report = self.run_plan(["tests_failed", "passed", "passed", "tests_failed"])
        self.assertEqual(len(report["candidates"]), 1)
        self.assertEqual(report["status"], "escalated")

    def test_reserved_test_name(self):
        with self.assertRaises(Unsupported):
            propose(
                self.issue,
                self.index,
                {**self.files, "tests/test_clientops_regression.py": encoded("")},
            )
