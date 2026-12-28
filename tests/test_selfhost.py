import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from deploy import configure


class Install(unittest.TestCase):
    def test_reject_unsafe_configuration(self):
        for origin in (
            "http://example.test",
            "https://app.test/path",
            "https://user@example.test",
            "https://a.test:99999",
            "https://app.test",
        ):
            with self.assertRaises(ValueError):
                configure.configure(origin, "test@example.test", "127.0.0.1")
        with self.assertRaises(ValueError):
            configure.configure("https://localhost", "test@example.test", "0.0.0.0")

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL required")
    def test_local_bootstrap(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "deploy"
            root.mkdir()
            (root.parent / "security").mkdir()
            for name in ("nginx.conf", "../security/clientops-realm.json"):
                shutil.copyfile(configure.ROOT / name, root / name)
            with patch.object(configure, "ROOT", root):
                args = ("https://127.0.0.1:18443", "owner@example.test", "127.0.0.1")
                configure.configure(*args)
                realm = json.loads((root / "state/realm.json").read_text())
                self.assertFalse(realm["registrationAllowed"])
                self.assertEqual(len(realm["users"]), 1)
                self.assertIn("CONFIGURE_TOTP", realm["users"][0]["requiredActions"])
                self.assertEqual(realm["clients"][0]["redirectUris"], [args[0] + "/auth/callback"])
                config = (root / "state/env").read_text()
                self.assertNotIn("KC_NORTH_ADMIN", config)
                with self.assertRaises(FileExistsError):
                    configure.configure(*args)
                self.assertEqual(config, (root / "state/env").read_text())
