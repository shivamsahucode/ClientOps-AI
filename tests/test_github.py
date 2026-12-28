import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import httpx

from clientops.github import configuration, context, history
from clientops.live import logs

NEW = "a" * 40
OLD = "b" * 40
AT = datetime(2026, 1, 1, tzinfo=timezone.utc)
DATE = "2025-12-10T00:00:00Z"
FUTURE = "2026-01-02T00:00:00Z"


class Github(unittest.IsolatedAsyncioTestCase):
    async def query(self, revision=NEW, status=200):
        self.paths = []

        def api(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "api.github.com")
            path = request.url.path.removeprefix("/repos/team/app/")
            self.paths.append(path)
            if path == "deployments":
                self.assertEqual(request.url.params["environment"], "production")
                data = [
                    dict(id=i, sha=sha, created_at=date, environment=env)
                    for i, sha, date, env in [
                        (4, NEW, FUTURE, "production"),
                        (3, NEW, DATE, "test"),
                        (2, NEW, DATE, "production"),
                        (1, OLD, DATE, "production"),
                    ]
                ]
            elif path in ("deployments/2/statuses", "deployments/1/statuses"):
                data = [
                    dict(created_at=FUTURE, state="failure"),
                    dict(
                        created_at=DATE if "/2/" in path else "2025-12-09T00:00:00Z",
                        state="success",
                    ),
                ]
            else:
                return httpx.Response(
                    status,
                    json={
                        "sha": revision,
                        "files": [
                            dict(
                                filename="checkout.py",
                                patch="private text",
                                additions=3,
                                deletions=2,
                            )
                        ],
                    },
                )
            return httpx.Response(200, json=data)

        async with httpx.AsyncClient(
            base_url="https://api.github.com/repos/team/app/", transport=httpx.MockTransport(api)
        ) as client:
            return dict(await history(client, "production", AT, revision))

    async def test_compare(self):
        rows = await self.query()
        self.assertEqual(len(self.paths), 4)
        self.assertIn("compare/" + OLD + "..." + NEW, self.paths)
        self.assertIn("matches build SHA", rows["github_deploy_0"])
        self.assertIn("checkout.py (+3/-2)", rows["github_code"])
        self.assertNotIn("private text", str(rows))

    async def test_unknown_build(self):
        rows = await self.query(None)
        self.assertIn("github_unlinked", rows)
        self.assertEqual(len(self.paths), 3)

    async def test_commit_fallback(self):
        rows = await self.query("c" * 40)
        self.assertIn("commits/" + "c" * 40, self.paths)
        self.assertIn("github_code", rows)

    async def test_partial_access(self):
        rows = await self.query(status=403)
        self.assertIn("github_deploy_0", rows)
        self.assertIn("github_code_unavailable", rows)


class Scope(unittest.TestCase):
    def test_scope(self):
        self.assertEqual(configuration("south"), {})
        with patch.dict(os.environ, {"CLIENTOPS_NORTH_GITHUB_REPO": "../untrusted"}):
            self.assertEqual(configuration("north"), {"GH_CONTEXT": "invalid"})
        self.assertEqual(context("south", "1", NEW, tuple), [])

    def test_no_trace_leak(self):
        with (
            patch("clientops.github.context") as lookup,
            httpx.Client(
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(200, json={"data": {"result": []}})
                ),
                base_url="http://localhost",
            ) as client,
        ):
            self.assertFalse(logs(client, "north", "a" * 32, tuple))
            lookup.assert_not_called()

    def test_timeout(self):
        with (
            patch.dict(os.environ, {"GH_CONTEXT": "team/app"}),
            patch("clientops.github.lookup", side_effect=TimeoutError("private text")),
        ):
            rows = context("north", "1", NEW, lambda k, v: (k, v))
            self.assertEqual(rows[0][0], "github_unavailable")
            self.assertNotIn("private text", str(rows))
