"""Exercise an isolated Compose project without modifying the default database."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def main():
    docker = shutil.which("docker")
    if not docker and sys.platform == "win32":
        docker = str(Path(os.environ["ProgramFiles"]) / "Docker/Docker/resources/bin/docker.exe")
    if not docker:
        raise SystemExit("Docker CLI unavailable")
    env = dict(
        os.environ,
        CLIENTOPS_DB_PORT="0",
        TEMPORAL_PORT="0",
        KEYCLOAK_PORT="0",
        MAILPIT_PORT="0",
        MAILPIT_SMTP_PORT="0",
        OPA_PORT="0",
        CLIENTOPS_TEST_ACCESS="1",
        CLIENTOPS_TEST_ANALYTICS="1",
        CLIENTOPS_TEST_POSTGRES="1",
        CLIENTOPS_TEST_TEMPORAL="1",
    )

    def run(*args):
        subprocess.run(
            args, cwd=ROOT, env=env, check=True, timeout=30 if args[1] == "info" else 1200
        )

    compose = [
        docker,
        "compose",
        "-f",
        str(ROOT / "compose.yaml"),
        "-p",
        f"clientops-test-{uuid4().hex}",
    ]

    def assigned_port(service, container_port):
        address = subprocess.check_output(
            [*compose, "port", service, container_port], cwd=ROOT, env=env, text=True, timeout=30
        ).strip()
        host, _, port = address.rpartition(":")
        if host != "127.0.0.1" or not 0 < int(port) <= 65535:
            raise RuntimeError(f"Unexpected {service} binding: {address}")
        print(f"Testing {service} on {address}", flush=True)
        return port

    run(*compose, "config", "--quiet")
    run(docker, "info", "--format", "{{.ServerVersion}}")
    try:
        run(*compose, "up", "-d", "--wait", "--wait-timeout", "240")
        env["CLIENTOPS_DB_PORT"] = assigned_port("db", "5432")
        env["TEMPORAL_PORT"] = assigned_port("temporal", "7233")
        env["KEYCLOAK_PORT"] = assigned_port("keycloak", "8080")
        env["MAILPIT_PORT"] = assigned_port("mailpit", "8025")
        env["MAILPIT_SMTP_PORT"] = assigned_port("mailpit", "1025")
        run(sys.executable, "-m", "clientops.setup_accounts")
        env["OPA_PORT"] = assigned_port("opa", "8181")
        run(
            *compose,
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "clientops_owner",
            "-d",
            "clientops",
            "-c",
            "SELECT version()",
        )
        run(sys.executable, "-m", "alembic", "upgrade", "head")
        run(sys.executable, "-m", "alembic", "current")
        run(sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v")
    finally:
        run(*compose, "down", "--volumes")


if __name__ == "__main__":
    main()
