import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from clientops.github import configuration


class WorkspaceGitHub(unittest.TestCase):
    def test_separate_repo_and_token(self):
        tenant = "org_" + uuid4().hex
        prefix = "CLIENTOPS_" + tenant.upper() + "_GITHUB_"
        with patch.dict(
            os.environ,
            {
                prefix + "REPO": "test/workspace",
                prefix + "ENVIRONMENT": "demo",
                prefix + "TOKEN": "fake",
                "CLIENTOPS_NORTH_GITHUB_TOKEN": "other",
            },
        ):
            self.assertEqual(
                configuration(tenant),
                {"GH_CONTEXT": "test/workspace", "GH_ENVIRONMENT": "demo", "GH_READ_TOKEN": "fake"},
            )
            self.assertEqual(configuration("org_" + uuid4().hex), {})
            self.assertEqual(configuration("../north"), {})
            os.environ[prefix + "TOKEN"] = ""
            self.assertEqual(configuration(tenant), {"GH_CONTEXT": "unauthenticated"})
