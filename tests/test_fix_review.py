"""Decision path tests with simulated principals and an in-memory review row."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException

from clientops.fix_review import Review, register_fixes
from clientops.quality import LABELS, check, report
from clientops.repo_sandbox import StaleRevision


class DecisionTests(TestCase):
    def setUp(self):
        app = FastAPI()
        self.store = Mock()
        db = Mock()
        self.store.connection.return_value = nullcontext(db)
        self.review = SimpleNamespace(
            requested_by="author",
            report=dict(
                status="pending",
                candidates=[
                    dict(
                        verified=True,
                        digest="a" * 64,
                        qa=report([check(k, "before", "after", True) for k in LABELS], "a" * 64),
                    )
                ],
            ),
        )
        self.first = db.execute.return_value.first
        self.first.return_value = self.review
        register_fixes(app, lambda: "north", self.store)
        self.endpoint = next(r.endpoint for r in app.routes if r.name == "review_fix")
        self.data = Review(
            incident=uuid4(),
            proposal=uuid4(),
            repository="demo/fixture",
            revision="b" * 40,
            digest="a" * 64,
            decision="approved",
        )
        for name in ("validate", "lock", "source", "bundle", "record"):
            setattr(self, name, self.enterContext(patch("clientops.fix_review." + name)))
        self.source.return_value = ("fixture", None)

    def decide(self, subject="other", role="approver"):
        request = SimpleNamespace(state=SimpleNamespace(principal=(subject, [role])))
        return self.endpoint(request, uuid4(), uuid4(), self.data, "north")

    def test_independent_approval(self):
        self.assertEqual(self.decide(), dict(decision="approved"))
        self.bundle.assert_called_once_with(("fixture", None), "b" * 40, "python")
        self.store._event.assert_called_once()

    def test_self_review_and_wrong_role(self):
        for subject, role in (("author", "approver"), ("other", "reviewer")):
            with self.assertRaises(HTTPException) as err:
                self.decide(subject, role)
            self.assertEqual(err.exception.status_code, 403)
        self.store._event.assert_not_called()

    def test_stale_revision(self):
        self.bundle.side_effect = StaleRevision
        with self.assertRaises(HTTPException) as err:
            self.decide()
        self.assertEqual(err.exception.status_code, 409)
        self.store._event.assert_not_called()

    def test_failed_or_replayed(self):
        self.review.report["candidates"][0]["verified"] = False
        for row in (self.review, None):
            self.first.return_value = row
            with self.assertRaises(HTTPException) as err:
                self.decide()
            self.assertEqual(err.exception.status_code, 409)
        self.store._event.assert_not_called()
