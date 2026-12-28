import unittest
from unittest.mock import patch

from fastapi import HTTPException

from clientops.learning import PROMPT, Label, replay, similarity, validate


class Learning(unittest.TestCase):
    def setUp(self):
        self.snap = dict(
            kind="workflow",
            scope="synthetic",
            prediction="release_config",
            terms=["payment", "failed"],
            signals=["trace", "config_change"],
        )
        self.label = Label(version="test", correct=True, explanation="Checked a fixture")

    def test_correct_and_corrected(self):
        self.assertEqual(validate(self.label, self.snap), "release_config")
        self.label.correct = False
        for invalid in ("", "release_config", "not_real"):
            self.label.correction = invalid
            with self.assertRaises(HTTPException):
                validate(self.label, self.snap)
        self.label.correction = "shared_dependency"
        self.assertEqual(validate(self.label, self.snap), "shared_dependency")

    def test_solution_requires_reference(self):
        self.label.solution = "Verify payment settings"
        with self.assertRaises(HTTPException):
            validate(self.label, self.snap)
        self.label.reference = "record-47"
        self.assertEqual(validate(self.label, self.snap), "release_config")
        self.label.solution = "token=hidden"
        with self.assertRaises(HTTPException):
            validate(self.label, self.snap)

    def test_scope(self):
        self.assertEqual(similarity(self.snap, self.snap), 100)
        self.assertEqual(similarity(self.snap, dict(self.snap, scope="live")), 0)
        self.assertEqual(similarity(self.snap, dict(self.snap, terms=["payment"], signals=[])), 0)
        self.assertEqual(similarity(self.snap, dict(self.snap, kind="alert")), 0)

    @patch("clientops.learning.httpx.Client")
    def test_remote_refused(self, client):
        api = client.return_value.__enter__.return_value
        api.get.return_value.raise_for_status.return_value.json.return_value = {
            "models": [{"name": "llama3.2:latest", "remote_host": "remote"}]
        }
        with self.assertRaises(HTTPException):
            replay(["trace"])
        api.post.assert_not_called()
        self.assertTrue(PROMPT.startswith("diagnosis-"))

    def test_alert(self):
        self.label.correct = False
        self.label.correction = "Connection pool too small"
        self.assertEqual(validate(self.label, dict(self.snap, kind="alert")), self.label.correction)
