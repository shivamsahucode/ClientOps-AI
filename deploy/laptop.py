"""Generate per-installation state and distribute only each service's inputs."""

import contextlib
import os
import shutil
import ssl
import subprocess
import sys
from pathlib import Path

import configure

ROOT = Path("/bootstrap")
STATE = ROOT / "deploy/state"
ORIGIN = "https://127.0.0.1:28443"


def initialize():
    configure.ROOT = STATE.parent
    for folder, name in (("deploy", "nginx.conf"), ("security", "clientops-realm.json")):
        dest = ROOT / folder
        dest.mkdir(exist_ok=True)
        shutil.copyfile(name, dest / name)
    if not STATE.exists():
        with contextlib.redirect_stdout(sys.stderr):
            configure.configure(ORIGIN, "owner@example.test", "127.0.0.1")
    cert = STATE / "tls/fullchain.pem"
    if subprocess.run(
        ["openssl", "x509", "-checkend", "86400", "-noout", "-in", str(cert)],
        stdout=subprocess.DEVNULL,
    ).returncode:
        subprocess.run(
            [
                "openssl",
                "x509",
                "-in",
                str(cert),
                "-signkey",
                str(STATE / "tls/key.pem"),
                "-days",
                "30",
                "-out",
                str(cert.with_suffix(".new")),
            ],
            check=True,
        )
        cert.with_suffix(".new").replace(cert)
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, STATE / "tls/key.pem")
    shutil.copyfile(STATE / "realm.json", "/kc/realm.json")
    Path("/kc/realm.json").chmod(0o644)
    shutil.copyfile(STATE / "nginx.conf", "/proxy/nginx.conf")
    for name in ("fullchain.pem", "key.pem"):
        shutil.copyfile(STATE / "tls" / name, Path("/proxy") / name)
    env = dict(line.split("=", 1) for line in (STATE / "env").read_text().splitlines())
    shared = "CLIENTOPS_NORTH_PASSWORD CLIENTOPS_SOUTH_PASSWORD CLIENTOPS_WORKSPACE_PASSWORD CLIENTOPS_INTEGRATION_KEY"
    for service, keys in {
        "db": "POSTGRES_PASSWORD",
        "identitydb": "KC_DB_PASSWORD",
        "workflowdb": "TEMPORAL_DB_PASSWORD",
        "kc": "KC_DB_PASSWORD KC_ADMIN_PASSWORD CLIENTOPS_FIRST_PASSWORD",
        "workflow": "TEMPORAL_DB_PASSWORD",
        "migration": shared + " POSTGRES_PASSWORD",
        "worker": shared + " CLIENTOPS_VIEWER_PASSWORD",
        "api": shared,
    }.items():
        path = Path("/") / service / "vars"
        path.write_text("".join(f"{key}={env[key]}\n" for key in keys.split()))
        path.chmod(0o444)
    print("Local setup complete", ORIGIN)


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["password"]:
        if not sys.stdout.isatty():
            raise SystemExit("Use an interactive terminal.")
        print(
            dict(line.split("=", 1) for line in (STATE / "env").read_text().splitlines())[
                "CLIENTOPS_FIRST_PASSWORD"
            ]
        )
    else:
        initialize()
