import unittest
from types import SimpleNamespace

import httpx

from clientops.lifecycle import observe

HEAD = "a" * 40
MERGE = "b" * 40


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.row = SimpleNamespace(pr_number=1, head_sha=HEAD, patch_id="test", lifecycle=None)
        self.pr = dict(
            number=1,
            merged=False,
            draft=True,
            state="open",
            updated_at="now",
            merge_commit_sha=MERGE,
            base=dict(ref="main"),
            head=dict(ref="clientops/test", sha=HEAD),
        )
        self.review = dict(
            id=1,
            user=dict(login="alice"),
            state="CHANGES_REQUESTED",
            body="private",
            commit_id=HEAD,
        )
        self.check = dict(conclusion="failure")
        self.data = {
            "pulls/1": self.pr,
            "pulls/1/reviews": [self.review],
            "pulls/1/comments": [],
            "issues/1/comments": [],
            "deployments": [dict(id=2, sha=MERGE, environment="production")],
            "deployments/2/statuses": [dict(state="success", id=3)],
        }

    def respond(self, request):
        self.assertEqual(request.method, "GET")
        key = request.url.path.lstrip("/")
        if key.endswith("/status"):
            return httpx.Response(200, json={"statuses": []})
        if key.endswith("/check-runs"):
            return httpx.Response(200, json={"check_runs": [self.check]})
        if key not in self.data:
            return httpx.Response(403)
        return httpx.Response(200, json=self.data[key])

    def refresh(self):
        with httpx.Client(
            base_url="https://example.test/", transport=httpx.MockTransport(self.respond)
        ) as api:
            result = observe(api, self.row, "production")
            if isinstance(self.row, SimpleNamespace):
                self.row.lifecycle = result
        return result

    def test_review_and_merge(self):
        draft = self.refresh()
        self.assertEqual(
            (draft["state"], draft["review"], draft["ci"]), ("draft", "changes_requested", "failed")
        )
        self.assertNotIn("private", str(draft))
        self.assertEqual(draft["comments"][0]["anchor"], "pullrequestreview-1")
        self.pr.update(state="closed", draft=False)
        self.assertEqual(self.refresh()["state"], "closed")
        self.pr.update(state="open")
        self.assertEqual(self.refresh()["state"], "open")
        self.pr.update(merged=True, state="closed")
        self.assertIsNone(self.refresh()["target"])
        self.review.update(state="APPROVED")
        self.assertIsNone(self.refresh()["target"])
        self.check.update(conclusion="success")
        merged = self.refresh()
        self.assertEqual(merged["target"], "production/2/3/" + MERGE)
        self.assertIsNone(merged["verification"])
        merged["verification"] = {"reference": "test"}
        self.assertTrue(self.refresh()["verification"])
        self.data["deployments"][0]["sha"] = HEAD
        self.assertIsNone(self.refresh()["verification"])

    def test_drift_sticky(self):
        self.pr["head"]["sha"] = MERGE
        self.assertTrue(self.refresh()["invalidated"])
        self.pr["head"]["sha"] = HEAD
        self.assertTrue(self.refresh()["invalidated"])

    def test_incomplete(self):
        del self.data["pulls/1/reviews"]
        self.assertEqual(self.refresh()["review"], "unknown")
