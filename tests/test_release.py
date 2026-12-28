"""Fast checks for the offline release review tools."""

import json
import shutil
import subprocess
import unittest

from scripts.check_images import counts, inventory, runtime_images
from scripts.check_release import risky


class ReleaseChecks(unittest.TestCase):
    def test_private_paths(self):
        for path in [
            ".env",
            ".env.local",
            "config/.env.prod",
            ".tools/scan.txt",
            "deploy/state/env",
            "id_rsa",
            "temp.key",
            "db.sqlite3",
        ]:
            with self.subTest(path=path):
                self.assertTrue(risky(path))
        for path in [".env.example", "migrations/env.py", "LICENSE", "docs/demo.webm"]:
            self.assertFalse(risky(path))

    def test_container_inventory(self):
        images = inventory()
        for prefix in [
            "postgres:",
            "grafana/otel-lgtm:",
            "openpolicyagent/opa:",
            "node:",
            "docker:",
            "ollama/ollama:",
        ]:
            self.assertTrue(any(image.startswith(prefix) for image in images), prefix)
        self.assertFalse(any("$" in image for image in images))

    def test_build_inputs_and_runtime_are_both_checked(self):
        self.assertIn("clientops-observability:phase37", runtime_images())
        self.assertIn("clientops-inference:minimal37", runtime_images())
        self.assertIn("clientops-database:phase37", runtime_images())
        self.assertNotIn("postgres:16", runtime_images())
        self.assertIn("grafana/otel-lgtm:0.44.0", inventory())
        self.assertNotIn("grafana/otel-lgtm:0.44.0", runtime_images())
        self.assertTrue(runtime_images() <= inventory())

    def test_even_unfixed_critical_findings_block_deployment(self):
        def finding(severity, state):
            return {"vulnerability": {"severity": severity, "fix": {"state": state}}}

        self.assertEqual(counts([]), (0, 0))
        self.assertEqual(
            counts(
                [
                    finding("Critical", "not-fixed"),
                    finding("Critical", "fixed"),
                    finding("High", "fixed"),
                    finding("Low", "fixed"),
                ]
            ),
            (2, 1),
        )

    @unittest.skipUnless(shutil.which("docker"), "Docker Compose required")
    def test_laptop_boundaries(self):
        config = json.loads(
            subprocess.check_output(
                [
                    "docker",
                    "compose",
                    "--env-file",
                    ".env.example",
                    "-f",
                    "laptop.yaml",
                    "--profile",
                    "ai",
                    "config",
                    "--format",
                    "json",
                ],
                text=True,
            )
        )
        services = config["services"]
        self.assertEqual(config["name"], "clientops-ai")
        self.assertEqual(services["setup"]["network_mode"], "none")
        self.assertEqual(services["ollama"]["profiles"], ["ai"])
        self.assertEqual([k for k, v in services.items() if v.get("ports")], ["proxy"])
        self.assertEqual(len(services["proxy"]["ports"]), 1)
        self.assertEqual(services["proxy"]["ports"][0]["host_ip"], "127.0.0.1")
        for name, service in services.items():
            self.assertFalse(service.get("privileged"))
            self.assertNotEqual(service.get("network_mode"), "host")
            self.assertNotIn("DOCKER_HOST", service.get("environment", {}))
            for mount in service.get("volumes", []):
                self.assertNotIn("docker.sock", str(mount))
                if mount["type"] == "bind":
                    self.assertTrue(mount["read_only"])
                if name != "setup" and mount["source"].startswith("init-"):
                    self.assertTrue(mount["read_only"])
                    self.assertNotEqual(mount["source"], "init-bootstrap")
