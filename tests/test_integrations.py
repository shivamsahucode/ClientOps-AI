import unittest
from unittest.mock import patch

import httpx

from clientops.integrations import check, validate
from clientops.publisher import PublicationError, publish


class Connections(unittest.TestCase):
    def test_read_check(self):
        config = dict(repository="org/demo", environment="test", token="reader", publisher="writer")
        paths = []

        def handle(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["Authorization"], "Bearer reader")
            paths.append(request.url.path)
            return httpx.Response(200, json={"full_name": "org/demo"} if len(paths) == 1 else [])

        client = httpx.Client(
            base_url="https://api.github.com/repos/org/demo/",
            headers={"Authorization": "Bearer reader"},
            transport=httpx.MockTransport(handle),
        )
        with patch("clientops.integrations.httpx.Client", return_value=client) as factory:
            self.assertEqual(check("north", "github", config), "healthy")
            self.assertNotIn("writer", str(factory.call_args))
            self.assertEqual(
                paths,
                ["/repos/org/demo", "/repos/org/demo/commits", "/repos/org/demo/deployments"],
            )
        with patch("clientops.publisher.credential") as legacy, self.assertRaises(PublicationError):
            publish({"repository": "org/demo"}, "", settings={"repository": "org/demo"})
        legacy.assert_not_called()

    def test_allowed_https_only(self):
        cfg = {"endpoint": "https://metrics.example.test", "token": "reader"}
        with (
            patch("clientops.integrations.endpoints", return_value=[cfg["endpoint"]]),
            patch("clientops.live.httpx.get", side_effect=httpx.ConnectError("private")) as get,
        ):
            validate("north", "prometheus", cfg)
            self.assertEqual(check("north", "prometheus", cfg), "failed")
            self.assertFalse(get.call_args.kwargs["follow_redirects"])
            self.assertEqual(get.call_args.args[0], cfg["endpoint"] + "/api/v1/query")
            self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer reader")
            self.assertEqual(
                check("north", "prometheus", dict(cfg, endpoint="https://other.example.test")),
                "failed",
            )
            get.assert_called_once()
