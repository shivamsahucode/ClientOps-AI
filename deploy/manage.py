"""Install, check or upgrade the self-hosted stack from the current source tree."""

import argparse
import json
import os
import re
import ssl
import subprocess
import sys
import urllib.request

from backup import DC, ROOT, STATE

SERVICES = {
    "db",
    "identity-db",
    "temporal-db",
    "keycloak",
    "temporal",
    "opa",
    "worker",
    "api",
    "proxy",
}


def compose(*args, env=None, output=False):
    cmd = list(DC)
    if (STATE / "engine").is_dir():
        cmd += ["-f", str(ROOT / "sandbox.yaml")]
    cmd += args
    return subprocess.run(
        cmd, cwd=ROOT, check=True, env=env, stdout=subprocess.PIPE if output else None, text=True
    ).stdout


def health(values):
    ids = compose("ps", "-q", output=True).split()
    if not ids:
        raise RuntimeError("Stack is down")
    statuses = subprocess.check_output(
        [
            "docker",
            "inspect",
            "-f",
            '{{index .Config.Labels "com.docker.compose.service"}} {{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}',
            *ids,
        ],
        text=True,
    )
    checks = {}
    for line in statuses.splitlines():
        service, status = line.split()
        checks.setdefault(service, []).append(status)
    print("Service status", checks)
    if len(checks.get("worker", [])) != int(values.get("WORKER_REPLICAS", "1")) or any(
        set(checks.get(name, [])) != {"healthy"} for name in SERVICES
    ):
        raise RuntimeError("Missing or unhealthy services")
    ctx = ssl.create_default_context()
    ctx.load_verify_locations(cafile=str(STATE / "tls/fullchain.pem"))
    client = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx)
    )
    with client.open(values["CLIENTOPS_PUBLIC_ORIGIN"] + "/health", timeout=8) as response:
        result = json.load(response)
    if (result.get("authentication"), result.get("orchestration"), result.get("status")) != (
        "oidc",
        "temporal",
        "ok",
    ):
        raise RuntimeError("Unexpected health response")
    print("Ready", values["CLIENTOPS_PUBLIC_ORIGIN"])


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["install", "health", "upgrade", "backup", "start", "stop"]
    )
    parser.add_argument("--release")
    args = parser.parse_args()
    path = STATE / "env"
    values = dict(
        line.split("=", 1)
        for line in path.read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    if any(key in os.environ and os.environ[key] != v for key, v in values.items()):
        raise RuntimeError("Unset conflicting deployment variables before continuing.")
    compose("config", "-q")
    if args.action == "health":
        return health(values)
    if args.action == "stop":
        return compose("stop")
    if args.action == "start":
        if not compose("images", "-q", "api", output=True).strip():
            compose("build", "api")
        compose("up", "-d", "--wait", "--wait-timeout", "420")
        return health(values)
    if args.action == "install":
        compose("build", "api")
    else:
        health(values)
        if args.action == "upgrade":
            if (
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", args.release or "")
                or args.release == values["RELEASE"]
            ):
                parser.error("Use a new release tag")
            compose("build", "api", env=dict(os.environ, RELEASE=args.release))
        compose("stop", "proxy", "api", "worker")
        try:
            compose("stop", "keycloak", "temporal")
            subprocess.run([sys.executable, str(ROOT / "backup.py"), "backup"], check=True)
        except BaseException:
            compose("start", "temporal", "keycloak", "worker", "api", "proxy")
            raise
        if args.action == "upgrade":
            new = path.with_suffix(".new")
            new.write_text(re.sub(r"(?m)^RELEASE=.*$", "RELEASE=" + args.release, path.read_text()))
            new.chmod(0o600)
            new.replace(path)
    compose("up", "-d", "--wait", "--wait-timeout", "420")
    health(values)


if __name__ == "__main__":
    main()
