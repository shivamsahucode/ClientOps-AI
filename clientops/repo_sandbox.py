"""Run one immutable, authorized revision with fixed, offline test profiles."""

import base64
import json
import re
import subprocess
from pathlib import PurePosixPath
from time import monotonic
from uuid import uuid4

from .code_index import committed_tree
from .remediation import DOCKER

IMAGE = "clientops-sandbox:23"
PROFILES = {
    "python": {".py", ".whl"},
    "node": {".js", ".cjs", ".mjs", ".tgz"},
    "java": {".java", ".jar"},
}
STATUSES = {
    0: "passed",
    10: "setup_failed",
    11: "tests_failed",
    12: "no_tests",
    13: "timed_out",
    137: "resource_limit",
}


def select_files(entries, runtime):
    selected = {}
    total = 0
    for entry in entries:
        if not entry:
            continue
        meta, raw = entry.split(b"\t", 1)
        mode, _, sha, size = meta.decode().split()
        name = raw.decode()
        path = PurePosixPath(name)
        if mode not in ("100644", "100755") or name != str(path) or path.is_absolute():
            continue
        if any(
            p.startswith(".") or p in {"node_modules", "build", "dist", "target", "__pycache__"}
            for p in path.parts
        ):
            continue
        if len(name) > 400 or not re.fullmatch(r"[\w@./ +()-]+", name):
            continue
        manifest = (runtime == "python" and name == "requirements.txt") or (
            runtime == "node" and path.name in {"package.json", "package-lock.json"}
        )
        if not manifest and path.suffix not in PROFILES[runtime]:
            continue
        if path.suffix in {".whl", ".jar", ".tgz"} and path.parts[0] != "vendor":
            continue
        total += int(size)
        if len(selected) >= 2000 or total > 24000000:
            raise ValueError("Test input exceeds local limits")
        selected[name] = (sha, int(size))
    return selected


class StaleRevision(Exception):
    pass


def bundle(authorized, revision, runtime):
    with committed_tree(*authorized) as (head, entries, git):
        if head != revision:
            raise StaleRevision
        selected = select_files(entries, runtime)
        if not selected:
            return {}
        raw = git(
            "--git-dir=tree",
            "cat-file",
            "--batch",
            data="".join(v[0] + "\n" for v in selected.values()).encode(),
        )
        files = {}
        offset = 0
        for name, (sha, size) in selected.items():
            header = f"{sha} blob {size}\n".encode()
            if not raw.startswith(header, offset):
                raise ValueError("Blob mismatch")
            start = offset + len(header)
            files[name] = base64.b64encode(raw[start : start + size]).decode()
            offset = start + size + 1
        return files


def execute(files, runtime, *, qa=None):
    image = (
        subprocess.run(
            [DOCKER, "image", "inspect", "--format", "{{.Id}}", IMAGE],
            capture_output=True,
            check=True,
            timeout=10,
        )
        .stdout.decode()
        .strip()
    )
    if not re.fullmatch("sha256:[a-f0-9]{64}", image):
        raise ValueError("Invalid local image")
    name = "clientops-test-" + uuid4().hex
    cmd = [
        DOCKER,
        "run",
        "--name",
        name,
        "--label=clientops.phase=23",
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--ulimit=nofile=256:256",
        "--ulimit=core=0:0",
        "--ipc=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=10001:10001",
        "--cpus=1",
        "--memory=512m",
        "--memory-swap=512m",
        "--pids-limit=64",
        "--ulimit=nofile=256:256",
        "--ulimit=cpu=25:28",
        "--ulimit=core=0:0",
        "--log-driver=none",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=128m,mode=1777",
        "-i",
        image,
    ]
    metrics = None
    start = monotonic()
    try:
        result = subprocess.run(
            cmd,
            input=json.dumps(dict(files=files, runtime=runtime, qa=qa)).encode(),
            stdout=subprocess.PIPE if qa else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=35,
        )
        if result.returncode not in STATUSES:
            raise RuntimeError("Runner unavailable")
        status = STATUSES[result.returncode]
        if qa and result.stdout and len(result.stdout) <= 2048:
            from .quality import measurements

            metrics = measurements(result.stdout)
    except subprocess.TimeoutExpired:
        status = "timed_out"
    finally:
        # --rm handles normal exits. Force cleanup on client timeouts and verify removal.
        subprocess.run([DOCKER, "rm", "-f", name], capture_output=True, timeout=10)
        remaining = subprocess.run(
            [DOCKER, "ps", "-aq", "--filter", "name=" + name],
            capture_output=True,
            timeout=10,
            check=True,
        )
        if remaining.stdout.strip():
            raise RuntimeError("Cleanup incomplete")
    return dict(
        status=status,
        runtime=runtime,
        files=len(files),
        image=image,
        duration_ms=round((monotonic() - start) * 1000),
        cleaned=True,
        metrics=metrics,
    )
