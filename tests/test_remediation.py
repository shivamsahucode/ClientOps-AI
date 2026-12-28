import os
import subprocess
import unittest
from unittest.mock import patch

from clientops import remediation as qa
from clientops.decision import rule
from clientops.models import Evidence

REPO = "team/demo"
TRACE = "a" * 32


def reviewed(reason="invalid_quote", tenant="north"):
    sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True, env=os.environ.copy()
    ).strip()
    rows = [
        Evidence(
            id=f"{tenant}:{source}:{TRACE}:{signal[:30]}",
            source=source,
            signal=signal,
            detail=(
                f"GitHub · Commit · https://github.com/{REPO}/commit/{sha} · File sample: checkout.py"
                if signal == "github_code"
                else signal
            ),
        )
        for source, signal in [
            ("obs", "trace"),
            ("obs", "span_" + reason),
            ("deploy", "log_" + reason),
            ("deploy", "github_code"),
        ]
    ]
    return {
        "status": "reviewed",
        "scenario": "live:" + TRACE,
        "result": {"review": rule(rows).model_dump(), "evidence": [r.model_dump() for r in rows]},
    }


class Engineering(unittest.TestCase):
    def test_scope(self):
        doc = reviewed()
        self.assertEqual(qa.scope(doc, REPO)[1], "invalid_quote")
        with self.assertRaises(qa.Unsupported):
            qa.scope(doc, REPO, "org_" + "1" * 32)
        for invalid in [
            dict(doc, status="running"),
            dict(doc, scenario="thin"),
            dict(doc, scenario="live:" + "b" * 32),
            reviewed("shipping_timeout"),
        ]:
            with self.assertRaises(qa.Unsupported):
                qa.scope(invalid, REPO)
        with self.assertRaises(qa.Unsupported):
            qa.scope(doc, "team/other")
        doc["result"]["review"]["evidence_ids"].pop()
        with self.assertRaises(qa.Unsupported):
            qa.scope(doc, REPO)

    def test_no_unapproved_source(self):
        for ref in ["HEAD", "../x", "a" * 40]:
            with self.assertRaises(qa.Unsupported):
                qa.approved_source(ref)

    def test_sandbox_boundaries(self):
        with patch.object(
            qa.subprocess, "run", side_effect=[subprocess.TimeoutExpired("docker", 30), None]
        ) as run:
            with self.assertRaises(subprocess.TimeoutExpired):
                qa.run_sandbox("image", "approved", "INC-006")
        cmd = run.call_args_list[0].args[0]
        for option in [
            "--network=none",
            "--read-only",
            "--user=10001:10001",
            "--cap-drop=ALL",
            "--memory=384m",
            "--cpus=1",
            "--pids-limit=48",
            "--pull=never",
        ]:
            self.assertIn(option, cmd)
        self.assertFalse(set(cmd).intersection({"--env", "-e", "-v", "--mount", "--privileged"}))
        self.assertEqual(
            run.call_args_list[1].args[0], [qa.DOCKER, "rm", "-f", cmd[cmd.index("--name") + 1]]
        )

    def test_no_false_positive(self):
        src = qa.approved_source(qa.scope(reviewed(), REPO)[0])
        recipe = qa.RECIPES["invalid_quote"]
        candidate, _ = qa.propose_patch(src, recipe)
        with patch.object(qa, "run_sandbox") as sandbox:
            with self.assertRaises(qa.Unsupported):
                qa.verify(src, candidate + "\nimport os", recipe, {}, "image")
            sandbox.assert_not_called()
            sandbox.return_value = {
                "observed": ["ok", 1, 1],
                "regression": "passed",
                "controls": {"test": True},
                "dependencies": True,
            }
            with self.assertRaises(qa.Unsupported):
                qa.reproduce(src, "invalid_quote", "image")
            sandbox.return_value["dependencies"] = False
            with self.assertRaises(qa.Unsupported):
                qa.verify(
                    src, candidate, recipe, {"fault": "INC-006", "expected": ["ok", 1, 1]}, "image"
                )

    @unittest.skipUnless(os.getenv("CLIENTOPS_TEST_COMMERCE") == "1", "requires Docker image")
    def test_real_sandboxes(self):
        for reason in qa.RECIPES:
            with (
                self.subTest(reason=reason),
                patch.dict(os.environ, CLIENTOPS_NORTH_GITHUB_REPO=REPO),
            ):
                report = qa.engineer(reviewed(reason))
                self.assertEqual(report["before"]["observed"][0], reason)
                self.assertEqual(report["before"]["regression"], "failed")
                self.assertEqual(report["after"]["regression"], "passed")
                self.assertEqual(report["after"]["observed"], report["test"]["expected"])
                self.assertEqual(report["digest"], qa.digest(report["diff"]))
                self.assertEqual(report["status"], "awaiting_human_review")
                self.assertEqual(report["sensitive_change"], reason == "duplicate_charge")
                self.assertTrue(report["diff"].startswith("--- a/commerce/app.py"))
                subprocess.run(
                    ["git", "apply", "--check", "--cached", "-"],
                    input=report["diff"].encode(),
                    check=True,
                    env=os.environ.copy(),
                )
