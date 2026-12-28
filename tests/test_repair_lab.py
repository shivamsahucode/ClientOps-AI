import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from clientops.blind_lab import TARGETS, properties, read_pinned
from clientops.lab_repair import Edit, apply_edit, investigate


class RepairLab(unittest.TestCase):
    def test_disjoint(self):
        for name in TARGETS:
            discovery = set(properties(name))
            hidden = set(properties(name, True))
            self.assertTrue(discovery and hidden and discovery.isdisjoint(hidden))

    def test_refuse_unpinned(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "index.js"
            path.write_text("changed")
            with self.assertRaises(ValueError):
                read_pinned(path, "0" * 64)

    def test_policy(self):
        for before, after in [
            ("abc", "abc"),
            ("abc", "require('extra')"),
            ("absent", "ok"),
            ("abc", "process.exit()"),
        ]:
            with self.assertRaises(ValueError):
                apply_edit("abc", Edit(before=before, after=after, explanation="x"))
        with self.assertRaises(ValueError):
            apply_edit("abc abc", Edit(before="abc", after="def", explanation="x"))

    def exercise(self, statuses):
        with (
            patch(
                "clientops.lab_repair.inputs", return_value=("const a=1;\n", {"test.js": "test"})
            ),
            patch("clientops.lab_repair.properties", side_effect=[["shown"], ["secret-input"]]),
            patch(
                "clientops.lab_repair.check",
                side_effect=[
                    dict(status=s, cleaned=True, image="same", duration_ms=1) for s in statuses
                ],
            ),
            patch(
                "clientops.lab_repair.propose",
                return_value=Edit(before="a=1", after="a=2", explanation="mock"),
            ) as model,
        ):
            result = investigate("ms")
            self.assertNotIn("secret-input", str(model.call_args_list))
            return result, model.call_count

    def test_no_failure_no_generation(self):
        result, count = self.exercise(["passed"] * 3)
        self.assertEqual((result["status"], count), ("no_failure", 0))

    def test_held_out_failure_blocks_review(self):
        seq = ["passed", "tests_failed", "tests_failed", "passed", "passed", "passed"]
        for last, status in [("passed", "pending_review"), ("tests_failed", "escalated")]:
            result, count = self.exercise(seq + [last])
            self.assertEqual((result["status"], count), (status, 1))

    def test_bad_baseline_and_flake_stop(self):
        for seq in [["tests_failed"], ["passed", "tests_failed", "passed"]]:
            result, count = self.exercise(seq)
            self.assertEqual((result["status"], count), ("inconclusive", 0))

    def test_lab_is_loopback_and_north_only(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from clientops.lab_api import register_lab

        tenant = "south"
        app = FastAPI()
        with (
            TemporaryDirectory() as folder,
            patch("clientops.lab_api.CACHE", Path(folder)),
            patch("clientops.identity.ORIGIN", "http://127.0.0.1:8000"),
        ):
            register_lab(app, lambda: tenant)
            with TestClient(app, client=("127.0.0.1", 50000)) as client:
                self.assertEqual(client.get("/repair-lab").status_code, 403)
                tenant = "north"
                self.assertEqual(client.get("/repair-lab").status_code, 200)
                self.assertEqual(
                    client.post("/repair-lab", json={"package": "not-pinned"}).status_code, 422
                )
            with TestClient(app, client=("192.0.2.4", 50000)) as client:
                self.assertEqual(client.get("/repair-lab").status_code, 403)
            with patch("clientops.identity.ORIGIN", "https://example.test"):
                app = FastAPI()
                register_lab(app, lambda: tenant)
                self.assertEqual(TestClient(app).get("/repair-lab").status_code, 404)

    def test_retry_uses_new_location_and_no_hidden_input(self):
        first = Edit(before="a=1", after="a=2", explanation="first")
        other = Edit(before="b=1", after="b=2", explanation="alternate")
        statuses = ["passed", "tests_failed", "tests_failed", "tests_failed"] + ["passed"] * 4
        with (
            patch(
                "clientops.lab_repair.inputs", return_value=("let a=1,b=1;\n", {"test.js": "test"})
            ),
            patch("clientops.lab_repair.properties", side_effect=[["shown"], ["held-out-case"]]),
            patch(
                "clientops.lab_repair.check",
                side_effect=[
                    dict(status=s, cleaned=True, image="same", duration_ms=1) for s in statuses
                ],
            ),
            patch("clientops.lab_repair.propose", side_effect=[first, first, other]) as model,
        ):
            result = investigate("ms")
            self.assertNotIn("held-out-case", str(model.call_args_list))
            self.assertEqual(
                result["attempts"], ["Regression failed", "Rejected edit", "Passed checks"]
            )
            self.assertIn("let a=1,b=2;", result["diff"])
