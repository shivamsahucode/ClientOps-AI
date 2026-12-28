import subprocess
from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import Mock, patch

from pydantic import ValidationError

from clientops.repo_sandbox import StaleRevision, bundle, execute, select_files
from clientops.repositories import Run


def entry(name, mode="100644", size=10):
    return f"{mode} blob {'1' * 40} {size}\t{name}".encode()


class RepositorySandbox(TestCase):
    def test_input(self):
        entries = [
            entry(n)
            for n in [
                "a.py",
                "../escape.py",
                "/tmp/root.py",
                ".env",
                "Dockerfile",
                ".hidden/secret.py",
                "vendor/a.whl",
                "file.whl",
                "requirements.txt",
                "app.java",
                "package.json",
                "dist/test.py",
                "node_modules/sample.js",
            ]
        ] + [entry("link.py", "120000")]
        self.assertEqual(
            set(select_files(entries, "python")), {"a.py", "requirements.txt", "vendor/a.whl"}
        )
        self.assertEqual(set(select_files(entries, "java")), {"app.java"})
        self.assertEqual(set(select_files(entries, "node")), {"package.json"})
        with self.assertRaises(ValueError):
            select_files([entry("huge.py", size=24000001)], "python")

    def test_no_custom_commands(self):
        valid = dict(repository="org/repo", revision="a" * 40, runtime="node")
        Run(**valid)
        for fields in ({"revision": "HEAD"}, {"runtime": "shell"}, {"command": "echo test"}):
            with self.assertRaises(ValidationError):
                Run(**{**valid, **fields})

    def test_stale(self):
        git = Mock()
        with patch(
            "clientops.repo_sandbox.committed_tree", return_value=nullcontext(("b" * 40, [], git))
        ):
            with self.assertRaises(StaleRevision):
                bundle(("somewhere", None), "a" * 40, "python")
        git.assert_not_called()

    @patch("clientops.repo_sandbox.subprocess.run")
    def test_cleanup_and_limits(self, run):
        run.side_effect = [
            Mock(stdout=b"sha256:" + b"a" * 64),
            subprocess.TimeoutExpired("docker", 35),
            Mock(),
            Mock(stdout=b""),
        ]
        result = execute({"test.py": "YQ=="}, "python")
        self.assertEqual(result["status"], "timed_out")
        command = run.call_args_list[1].args[0]
        for flag in (
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--user=10001:10001",
            "--security-opt=no-new-privileges",
            "--memory=512m",
            "--cpus=1",
            "--pids-limit=64",
            "--pull=never",
        ):
            self.assertIn(flag, command)
        self.assertFalse(
            any(s.startswith(("--volume", "--mount", "--privileged")) for s in command)
        )
        self.assertEqual(run.call_args_list[2].args[0][1:3], ["rm", "-f"])
        self.assertEqual(run.call_args_list[3].args[0][1], "ps")

    @patch("clientops.repo_sandbox.subprocess.run")
    def test_cleanup_failure(self, run):
        run.side_effect = [
            Mock(stdout=b"sha256:" + b"a" * 64),
            Mock(returncode=0),
            Mock(),
            Mock(stdout=b"still running"),
        ]
        with self.assertRaises(RuntimeError):
            execute({}, "java")
