import unittest
from unittest.mock import patch

import httpx

from clientops.knowledge import Answer, Question, passages, respond


class Knowledge(unittest.TestCase):
    def test_overlap(self):
        body = "a" * 1075 + "billing timeout " + "b" * 700
        self.assertEqual(sum("billing timeout" in p for p in passages(body)), 2)
        self.assertTrue(all(len(p) <= 1100 for p in passages("x" * 40000)))

    def test_safe_fallback(self):
        question = Question(question="billing timeout", generate=True)
        sources = [{"title": "Guide", "passage": "Review queue."}]
        with patch("clientops.knowledge.generate", side_effect=httpx.ConnectError("offline")):
            self.assertEqual(
                respond(question, sources), dict(status="unavailable", sources=sources)
            )
        with patch(
            "clientops.knowledge.generate", return_value=Answer(answer="Unsupported", citations=[2])
        ):
            self.assertEqual(
                respond(question, sources), dict(status="insufficient", sources=sources)
            )
        with patch("clientops.knowledge.generate") as model:
            self.assertEqual(respond(question, [])["status"], "empty")
            self.assertEqual(respond(Question(question="billing"), sources)["status"], "search")
            model.assert_not_called()
