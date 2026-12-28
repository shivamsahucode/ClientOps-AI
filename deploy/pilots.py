"""Run only the three bundled, trusted examples. Never execute imported repositories."""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"
sys.path.insert(0, str(ROOT))
from clientops.code_index import LANGUAGES, analyze_file  # noqa: E402

# Service, source, endpoint, metric, expected contract, failing HTTP response.
CASES = [
    ("tasks", "app.cjs", "/tasks?age=60", "session_seconds", 900, 401),
    ("inventory", "src/main/java/local/stock/Inventory.java", "/dispatch", "stock_delta", 1, 409),
    ("booking", "app.py", "/reserve?room=7", "timeout_ms", 500, 504),
]


def candidate(source, kind, actual, expected):
    if kind not in {c[3] for c in CASES} or type(actual) is not int or type(expected) is not int:
        raise ValueError("Unknown contract")
    if actual == expected or not 0 < expected <= 1000000 or not 0 <= actual <= 1000000:
        raise ValueError("Invalid contract change")
    pattern = rf"(?m)^( *(?:private static final int |const )?{kind.upper()} *= *)\d+(;? *)$"
    matches = list(re.finditer(pattern, source))
    if len(matches) != 1 or matches[0][0].split("=")[1].strip(" ;") != str(actual):
        raise ValueError("No unique matching numeric setting")
    return re.sub(pattern, lambda m: m[1] + str(expected) + m[2], source)


def git(folder, *args):
    return subprocess.check_output(
        ["git", "-c", "core.autocrlf=false", *args], cwd=folder, text=True
    ).strip()


def launch(folder, name, port):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "HOME",
            "COMSPEC",
            "PATHEXT",
            "WINDIR",
            "JAVA_HOME",
        }
    }
    if name == "tasks":
        env["NODE_PATH"] = str(TOOLS / "node17/node_modules")
        cmd = ["node", "app.cjs", str(port)]
    elif name == "booking":
        cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ]
    else:
        java = TOOLS / "java17"
        if (java / "jdk21.0.13_1").exists():
            env["JAVA_HOME"] = str(java / "jdk21.0.13_1")
        mvn = java / "apache-maven-3.9.9/bin/mvn.cmd"
        command = [str(mvn) if mvn.exists() else "mvn", "-o", "-q", "package"]
        if (java / "repository").exists():
            command.append("-Dmaven.repo.local=" + str(java / "repository"))
        subprocess.run(command, cwd=folder, env=env, check=True, timeout=180)
        cmd = [
            str(Path(env["JAVA_HOME"]) / "bin/java") if "JAVA_HOME" in env else "java",
            "-jar",
            "target/inventory-1.0.jar",
            "--server.address=127.0.0.1",
            f"--server.port={port}",
        ]
    return subprocess.Popen(cmd, cwd=folder, env=env, stdout=subprocess.DEVNULL)


def probe(folder, case, fixed=False):
    name, _, path, kind, expected, status = case
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = launch(folder, name, port)
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=10
        ) as client:
            for _ in range(200):
                if process.poll() is not None:
                    raise RuntimeError(name + " failed to start")
                try:
                    client.get("/ready")
                    break
                except httpx.ConnectError:
                    time.sleep(0.15)
            method = "GET" if name == "tasks" else "POST"
            start = time.time_ns()
            r = client.request(method, path)
            end = time.time_ns()
            if fixed:
                assert r.status_code == 200
                if name == "tasks":
                    assert r.json()["tasks"] and client.get("/tasks?age=900").status_code == 401
                if name == "inventory":
                    assert r.json()["stock"] == 9 and client.post(path).json()["stock"] == 8
                if name == "booking":
                    assert r.json()["room"] == 7 and client.post(path).status_code == 409
                return
            assert r.status_code == status
            actual = r.json()[kind]
            assert type(actual) is int and actual != expected
            return dict(
                name=name,
                method=method,
                status=r.status_code,
                kind=kind,
                expected=expected,
                actual=actual,
                start=str(start),
                end=str(end),
            )
    finally:
        process.terminate()
        process.wait(timeout=10)


def main():
    run = TOOLS / ("pilots-" + uuid4().hex[:10])
    run.mkdir(parents=True)
    print("Local review directory", run, flush=True)
    reports = []
    for case in CASES:
        name, path, endpoint, *_ = case
        folder = run / name
        shutil.copytree(
            ROOT / "examples/pilots" / name,
            folder,
            ignore=shutil.ignore_patterns("node_modules", "target", "__pycache__", ".git"),
        )
        git(folder, "init", "-q")
        git(
            folder,
            "add",
            "--",
            path,
            {"tasks": "package.json", "booking": "requirements.txt", "inventory": "pom.xml"}[name],
        )
        git(
            folder,
            "-c",
            "user.name=Local pilot",
            "-c",
            "user.email=pilot@example.test",
            "commit",
            "-qm",
            "Pilot baseline [skip ci]",
        )
        source = git(folder, "show", "HEAD:" + path) + "\n"
        index = analyze_file(LANGUAGES[Path(path).suffix], source)
        report = probe(folder, case)
        assert any(
            r["path"] == endpoint.split("?")[0] and r["method"] == report["method"]
            for r in index["routes"]
        )
        reports.append(dict(report, base=git(folder, "rev-parse", "HEAD"), index=index))
        print(name, index["language"], index["routes"], report["status"], flush=True)
    evidence = run / "observations.json"
    evidence.write_text(json.dumps(reports, indent=2))
    subprocess.run(
        [sys.executable, "deploy/live_test.py", "--observations", str(evidence)],
        cwd=ROOT,
        check=True,
    )
    for case, report in zip(CASES, reports, strict=True):
        name, path, _, kind, expected, _ = case
        folder = run / name
        file = folder / path
        file.write_text(candidate(file.read_text(), kind, report["actual"], expected))
        probe(folder, case, True)
        patch = subprocess.check_output(
            ["git", "-c", "core.autocrlf=false", "diff", "--", path], cwd=folder
        ).decode()
        subprocess.run(
            ["git", "apply", "--reverse", "--check", "-"],
            input=patch.encode(),
            cwd=folder,
            check=True,
        )
        assert patch.startswith("diff --git")
        (run / (name + ".patch")).write_bytes(patch.encode())
        (run / (name + ".md")).write_text(
            f"# Review {name} contract correction\n\nBase `{report['base']}`. "
            f"Observed HTTP {report['status']} with {kind}={report['actual']}. "
            f"Proposed value {expected}. Replay and boundary check passed. Pending human approval.\n"
        )
        print(name, "verified, awaiting review", flush=True)


if __name__ == "__main__":
    main()
