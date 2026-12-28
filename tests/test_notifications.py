import unittest
from unittest.mock import patch

from pydantic import ValidationError

from clientops.notifications import Read, draft, send, stages


class Notices(unittest.TestCase):
    def test_visibility(self):
        for event in ("candidate_verified", "review_escalated", "fix_escalated", "fix_pending"):
            self.assertIn(event, stages(["approver"]))
            self.assertNotIn(event, stages(["support"]))
        self.assertIn("alert_assign", stages(["investigator"]))
        self.assertIn("alert_acknowledge", stages(["support"]))
        self.assertNotIn("resolved", draft("reviewed"))
        self.assertIn("resolved", draft("resolved"))

    def test_personal(self):
        with self.assertRaises(ValidationError):
            Read(ids=[1], subject="someone")
        with self.assertRaises(ValidationError):
            Read(ids=list(range(51)))

    @patch("clientops.notifications.credential", return_value="test-password")
    @patch("clientops.notifications.smtplib.SMTP")
    def test_smtp(self, client, secret):
        smtp = client.return_value.__enter__.return_value
        send(
            "email",
            dict(
                host="example.test",
                recipient="ops@example.test",
                username="user",
                password_key="KEY",
            ),
            "Incident assigned",
            "evt",
        )
        self.assertEqual([x[0] for x in smtp.method_calls], ["starttls", "login", "send_message"])
        self.assertNotIn("test-password", str(smtp.send_message.call_args.args[0]))

    @patch("clientops.notifications.httpx.post")
    @patch("clientops.notifications.credential")
    def test_webhook(self, secret, post):
        secret.return_value = "http://example.test"
        with self.assertRaises(ValueError):
            send("webhook", dict(webhook_key="KEY"), "notice", "evt")
        post.assert_not_called()
        secret.return_value = "https://example.test/hook"
        send("webhook", dict(webhook_key="KEY"), "notice", "evt")
        self.assertEqual(post.call_args.kwargs["json"], {"text": "notice"})
        self.assertEqual(post.call_args.kwargs["headers"]["Idempotency-Key"], "evt")
