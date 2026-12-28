"""Fail closed on missing scans, sensitive paths or an unexpected publication history."""

import argparse
import json
import re
import subprocess
from pathlib import Path


def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf-8").strip()


def risky(name):
    path = Path(name)
    return (
        any(
            part.lower() in {".tools", ".venv", "node_modules", "backups", ".aws", ".ssh"}
            for part in path.parts
        )
        or name.startswith("deploy/state/")
        or path.name.lower() in {".npmrc", ".netrc", "id_rsa", "id_ed25519"}
        or (path.name.lower().startswith(".env") and path.name != ".env.example")
        or path.suffix.lower()
        in {
            ".pem",
            ".key",
            ".log",
            ".db",
            ".sqlite",
            ".sqlite3",
            ".pfx",
            ".p12",
            ".bak",
            ".dump",
            ".tmp",
        }
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gitleaks", default="gitleaks")
    parser.add_argument(
        "--snapshot",
        action="store_true",
        help="Require one local commit, noreply identity and no remotes",
    )
    args = parser.parse_args()
    if Path(git("rev-parse", "--show-toplevel")).resolve() != Path.cwd().resolve():
        raise SystemExit("Run from the repository root.")
    if args.snapshot and git("status", "--porcelain", "--untracked-files=all", "--ignored"):
        raise SystemExit("Snapshot includes extra local files or edits.")
    if git("status", "--porcelain", "--untracked-files=all"):
        raise SystemExit("Review uncommitted changes first.")
    if args.snapshot:
        if (
            git("remote")
            or git("rev-list", "--all", "--count") != "1"
            or git("rev-parse", "--is-shallow-repository") != "false"
        ):
            raise SystemExit("Expected an independent local root commit.")
        for email in git("log", "--all", "--format=%ae%n%ce").splitlines():
            if not re.fullmatch(r"[a-zA-Z0-9+_-]+@users\.noreply\.github\.com", email):
                raise SystemExit("Review commit email privacy.")
    paths = git("ls-files", "-z").strip("\0").split("\0")
    if any(risky(p) for p in paths):
        raise SystemExit("Review sensitive filenames before publishing.")
    for path in paths:
        if Path(path).is_symlink():
            raise SystemExit("Review symlinks before publishing.")
    for required in ["LICENSE", "SECURITY.md", "README.md", "portfolio/ms-LICENSE.txt"]:
        if required not in paths:
            raise SystemExit(f"Missing {required}")
    for workflow in Path(".github/workflows").glob("*.y*ml"):
        data = workflow.read_text(encoding="utf8")
        if not re.search(r"^on: workflow_dispatch$", data, re.M):
            raise SystemExit("Review workflow triggers.")
    for mode in [["git", "--log-opts=--all"], ["dir"]]:
        subprocess.run([args.gitleaks, *mode, "--redact=100", "."], check=True)
    print(json.dumps({"reviewed_files": len(paths), "tree": git("rev-parse", "HEAD^{tree}")}))
    print("Source checks only. Review dependencies, media and deployment findings separately.")


if __name__ == "__main__":
    main()
