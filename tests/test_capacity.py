import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from clientops.api import DashboardAssets
from clientops.worker import worker_limits


class Capacity(unittest.TestCase):
    def test_worker_limits(self):
        with patch.dict(os.environ, CLIENTOPS_ACTIVITY_SLOTS="3", CLIENTOPS_QUEUE_RATE="12"):
            self.assertEqual(
                worker_limits(),
                {
                    "max_concurrent_activities": 3,
                    "max_task_queue_activities_per_second": 12,
                },
            )
            for key, value in [("CLIENTOPS_ACTIVITY_SLOTS", "0"), ("CLIENTOPS_QUEUE_RATE", "1001")]:
                with patch.dict(os.environ, {key: value}), self.assertRaises(ValueError):
                    worker_limits()

    def test_cache_scope(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "static").mkdir()
            (root / "static/app.js").write_text("test")
            (root / "manifest.json").write_text("{}")
            app = FastAPI()
            app.mount("/_next", DashboardAssets(directory=folder))
            with TestClient(app) as client:
                asset = client.get("/_next/static/app.js")
                self.assertEqual(asset.headers["cache-control"], "public, max-age=3600")
                hit = client.get(
                    "/_next/static/app.js", headers={"If-None-Match": asset.headers["etag"]}
                )
                self.assertEqual(hit.status_code, 304)
                self.assertNotIn("cache-control", client.get("/_next/manifest.json").headers)
                self.assertNotIn("cache-control", client.get("/_next/static/missing.js").headers)
