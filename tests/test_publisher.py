import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from test_remediation import REPO, reviewed

from clientops import publisher
from clientops import remediation as qa
from clientops.approvals import validate_candidate


class GitHubDraft(unittest.TestCase):
    def setUp(self):
        self.binding = dict(
            patch_id=str(uuid4()),
            repository=REPO,
            base_revision="a" * 40,
            digest="d" * 64,
            action="draft_pr",
        )
        self.main = "a" * 40
        self.tree = "b" * 40
        self.head = "c" * 40
        self.branch = "clientops/" + self.binding["patch_id"]
        self.exists = False
        self.pulls = []
        self.writes = []
        self.api = self.enterContext(
            httpx.Client(
                base_url=f"https://api.github.com/repos/{REPO}/",
                transport=httpx.MockTransport(self.github),
            )
        )

    def github(self, request):
        path = request.url.path.removeprefix("/repos/" + REPO).strip("/")
        if request.method == "POST":
            body = json.loads(request.content)
            self.writes.append(path)
            if path == "git/trees":
                self.assertEqual(body["base_tree"], "e" * 40)
                self.assertEqual(
                    body["tree"],
                    [dict(path="commerce/app.py", mode="100644", type="blob", content="verified")],
                )
                value = {"sha": "b" * 40}
            elif path == "git/commits":
                self.assertEqual(body["parents"], [self.main])
                self.assertIn("[skip ci]", body["message"])
                value = {"sha": self.head}
            elif path == "git/refs":
                self.assertEqual(body, dict(ref="refs/heads/" + self.branch, sha=self.head))
                self.exists = True
                value = {}
            elif path == "pulls":
                self.assertIs(body["draft"], True)
                self.assertEqual(body["base"], "main")
                self.assertEqual(body["head"], self.branch)
                value = dict(
                    number=7,
                    draft=True,
                    state="open",
                    base=dict(ref="main", sha=self.main),
                    head=dict(ref=self.branch, sha=self.head, repo=dict(full_name=REPO)),
                )
                self.pulls.append(value)
            else:
                self.fail("Unexpected write " + path)
        else:
            self.assertEqual(request.method, "GET")
            if not path:
                value = dict(private=True, full_name=REPO, default_branch="main")
            elif path == "git/ref/heads/main":
                value = {"object": {"sha": self.main}}
            elif path == "git/commits/" + self.main:
                value = {"tree": {"sha": "e" * 40}}
            elif path == "git/ref/heads/" + self.branch:
                if not self.exists:
                    return httpx.Response(404)
                value = {"object": {"sha": self.head}}
            elif path == "git/commits/" + self.head:
                value = {"tree": {"sha": self.tree}, "parents": [{"sha": self.main}]}
            elif path == "pulls":
                self.assertEqual(request.url.params["state"], "all")
                value = self.pulls
            else:
                self.fail("Unexpected read " + path)
        return httpx.Response(200, json=value)

    def publish(self):
        return publisher.create_draft(self.api, self.binding, "verified")

    def test_draft_and_retry_after_lost_response(self):
        self.assertEqual(self.publish(), (self.head, 7))
        self.assertEqual(self.writes, ["git/trees", "git/commits", "git/refs", "pulls"])
        self.assertEqual(self.publish(), (self.head, 7))
        self.assertEqual(self.writes.count("pulls"), 1)
        self.assertEqual(self.writes.count("git/refs"), 1)

    def test_divergent_branch(self):
        self.exists = True
        self.tree = "f" * 40
        with self.assertRaises(publisher.PublicationError):
            self.publish()
        self.assertEqual(self.writes, ["git/trees"])

    def test_closed_draft(self):
        self.publish()
        self.pulls[0]["state"] = "closed"
        with self.assertRaises(publisher.PublicationError):
            self.publish()
        self.assertEqual(self.writes.count("pulls"), 1)

    def test_stale_base(self):
        self.main = "1" * 40
        with self.assertRaises(publisher.PublicationError):
            self.publish()
        self.assertFalse(self.writes)

    def test_workspace_publisher(self):
        tenant = "org_" + uuid4().hex
        prefix = "CLIENTOPS_" + tenant.upper() + "_GITHUB_"
        with (
            patch.dict(
                os.environ,
                {
                    prefix + "REPO": REPO,
                    prefix + "PR_TOKEN": "org-only",
                    "CLIENTOPS_NORTH_GITHUB_PR_TOKEN": "wrong",
                },
            ),
            patch.object(
                publisher.httpx,
                "Client",
                return_value=httpx.Client(
                    base_url=f"https://api.github.com/repos/{REPO}/",
                    transport=httpx.MockTransport(self.github),
                ),
            ) as client,
        ):
            self.assertEqual(publisher.publish(self.binding, "verified", tenant), (self.head, 7))
            self.assertEqual(client.call_args.kwargs["headers"]["Authorization"], "Bearer org-only")
            with self.assertRaises(publisher.PublicationError):
                publisher.publish(dict(self.binding, repository="other/repo"), "verified", tenant)
            client.assert_called_once()

    def test_no_reader_fallback(self):
        with (
            patch.object(publisher, "setting", return_value=REPO),
            patch.object(publisher, "credential", side_effect=RuntimeError) as secret,
        ):
            with self.assertRaises(publisher.PublicationError):
                publisher.publish(self.binding, "verified")
            secret.assert_called_once_with("CLIENTOPS_NORTH_GITHUB_PR_TOKEN")

    def test_tamper_rejected(self):
        with patch.dict(os.environ, CLIENTOPS_NORTH_GITHUB_REPO=REPO):
            doc = reviewed()
            rev, reason, ids = qa.scope(doc, REPO)
            candidate, diff = qa.propose_patch(qa.approved_source(rev), qa.RECIPES[reason])
            self.binding.update(base_revision=rev, digest=qa.digest(diff))
            checks = dict(
                unit=True,
                ns=150000,
                lines=10,
                covered=9,
                dependencies=True,
                controls=dict(
                    legacy=True,
                    current=True,
                    missing_region=True,
                    merchant_block=True,
                    invalid_fees=True,
                    reject_unknown=True,
                ),
            )
            report = dict(
                self.binding,
                diff=diff,
                evidence_ids=ids,
                function="checkout",
                sensitive_change=False,
                test=dict(fault="INC-006", expected=["ok", 1, 1]),
                before=dict(checks, observed=["invalid_quote", 0, 1], regression="failed"),
                after=dict(checks, observed=["ok", 1, 1], regression="passed"),
            )
            report["qa"] = qa.checkout_report(
                report["digest"],
                qa.approved_source(rev),
                candidate,
                report["before"],
                report["after"],
            )
            self.assertEqual(validate_candidate(doc, report, self.binding), candidate)
            for change in [
                dict(diff=diff + "x"),
                dict(after=dict(report["after"], dependencies=False)),
                dict(evidence_ids=[]),
                dict(base_revision="e" * 40),
            ]:
                with self.assertRaises(HTTPException):
                    validate_candidate(doc, dict(report, **change), self.binding)
