"""Trusted image entry point. Child output never crosses the container boundary."""

import base64
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from time import monotonic

ROOT = Path("/tmp/project")
DEADLINE = monotonic() + 25
PY_TEST = """
import sys, unittest
suite = unittest.defaultTestLoader.discover('tests' if __import__('os').path.isdir('tests') else '.')
if not suite.countTestCases():
    sys.exit(12)
result = unittest.TextTestRunner().run(suite)
sys.exit(0 if result.wasSuccessful() else 1)
"""


def run(command, failure):
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=max(0, DEADLINE - monotonic()),
        )
    except subprocess.TimeoutExpired:
        sys.exit(13)
    if result.returncode:
        sys.exit(12 if command[-1] == PY_TEST and result.returncode == 12 else failure)


def main():
    request = json.load(sys.stdin)
    ROOT.mkdir()
    os.chdir(ROOT)
    for name, encoded in request["files"].items():
        path = Path(name)
        if path.is_absolute() or ".." in path.parts:
            sys.exit(14)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(encoded, validate=True))

    seed = [{"id": 1, "sku": "demo-item", "stock": 4}]
    Path("/tmp/seed.json").write_text(json.dumps(seed))
    with sqlite3.connect("/tmp/test.db") as db:
        db.execute("CREATE TABLE inventory(id INTEGER PRIMARY KEY,sku TEXT,stock INTEGER)")
        db.executemany("INSERT INTO inventory VALUES(:id,:sku,:stock)", seed)
    db.close()
    os.environ.update(CLIENTOPS_TEST_DB="/tmp/test.db", CLIENTOPS_SEED="/tmp/seed.json")
    if request["runtime"] == "python":
        if Path("requirements.txt").is_file():
            run(
                [
                    "python",
                    "-I",
                    "-m",
                    "pip",
                    "--isolated",
                    "install",
                    "--disable-pip-version-check",
                    "--no-index",
                    "--only-binary=:all:",
                    "--no-cache-dir",
                    "--find-links=vendor",
                    "--target=/tmp/deps",
                    "-r",
                    "requirements.txt",
                ],
                10,
            )
            os.environ["PYTHONPATH"] = "/tmp/deps"
        if request.get("qa"):
            run(["python", "-P", "-B", "-m", "pip", "--isolated", "check"], 10)
            run(["python", "-B", "/opt/qa_probe.py", json.dumps(request["qa"])], 11)
            with open("/tmp/qa-result", "rb") as stream:
                data = json.loads(stream.read(2048))
            print(json.dumps(data), flush=True)
            if not data["ok"]:
                sys.exit(11)
        else:
            run(["python", "-B", "-c", PY_TEST], 11)
    elif request["runtime"] == "node":
        if Path("package.json").exists():
            mode = "ci" if Path("package-lock.json").exists() else "install"
            run(
                [
                    "node",
                    "/opt/npm/bin/npm-cli.js",
                    mode,
                    "--offline",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                ],
                10,
            )
        tests = sorted(
            str(p)
            for p in ROOT.rglob("*")
            if p.is_file()
            and "node_modules" not in p.parts
            and "vendor" not in p.parts
            and p.suffix in (".js", ".cjs", ".mjs")
            and (p.stem.endswith((".test", ".spec")) or "test" in p.parts or "tests" in p.parts)
        )
        if not tests:
            sys.exit(12)
        run(["node", "--test", "--test-concurrency=1", *tests], 11)
    elif request["runtime"] == "java":
        sources = sorted(str(p) for p in ROOT.rglob("*.java"))
        if not any(p.endswith("/SandboxTest.java") for p in sources):
            sys.exit(12)
        run(
            [
                "javac",
                "-J-Xmx192m",
                "-proc:none",
                "-cp",
                "vendor/*",
                "-d",
                "/tmp/classes",
                *sources,
            ],
            10,
        )
        run(["java", "-Xmx192m", "-ea", "-cp", "/tmp/classes:vendor/*", "SandboxTest"], 11)
    else:
        sys.exit(14)


if __name__ == "__main__":
    main()
