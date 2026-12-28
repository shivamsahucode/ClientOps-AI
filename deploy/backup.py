"""Small installations only. Dump each database into a separately authenticated archive."""

import argparse
import base64
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state"
DC = ["docker", "compose", "--env-file", str(STATE / "env"), "-f", str(ROOT / "compose.yaml")]
DATABASES = [
    ("db", "clientops_owner", "clientops", "incidents"),
    ("identity-db", "keycloak", "keycloak", "user_entity"),
    ("temporal-db", "temporal", "temporal", "namespaces"),
    ("temporal-db", "temporal", "temporal_visibility", "executions_visibility"),
]


def pg(service, *args, data=None):
    return subprocess.run(
        DC + ["exec", "-T", service, *args], input=data, capture_output=True, check=True
    ).stdout


def sql(service, user, name, statement):
    return (
        pg(
            service,
            "psql",
            "-X",
            "-qAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            user,
            "-d",
            name,
            data=statement.encode(),
        )
        .decode()
        .strip()
    )


def backup(cipher):
    directory = ROOT / "backups"
    directory.mkdir(mode=0o700, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    target = directory / stamp
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        folder = Path(tmp) / stamp
        folder.mkdir(mode=0o700)
        for service, user, name, _ in DATABASES:
            raw = pg(service, "pg_dump", "-Fc", "-U", user, name)
            nonce = os.urandom(12)
            (folder / (name + ".enc")).write_bytes(
                nonce + cipher.encrypt(nonce, raw, (stamp + ":" + name).encode())
            )
        folder.rename(target)
    print("Created encrypted backup", target)
    return target


def restore(cipher, folder, drill):
    if not drill:
        running = subprocess.check_output(
            DC + ["ps", "--services", "--status", "running"], text=True
        )
        if set(running.split()) - {"db", "identity-db", "temporal-db"}:
            raise RuntimeError("Recovery requires only fresh database services.")
        for service, user, name, _ in DATABASES:
            exists = sql(
                service, user, "postgres", f"SELECT 1 FROM pg_database WHERE datname='{name}'"
            )
            if exists and sql(
                service, user, name, "SELECT 1 FROM pg_tables WHERE schemaname='public' LIMIT 1"
            ):
                raise RuntimeError("Refusing a nonempty destination")

    def decode(name):
        sealed = (folder / (name + ".enc")).read_bytes()
        return cipher.decrypt(sealed[:12], sealed[12:], (folder.name + ":" + name).encode())

    for _, _, name, _ in DATABASES:
        decode(name)
    if not drill:
        env = dict(
            line.split("=", 1) for line in (STATE / "env").read_text().splitlines() if "=" in line
        )
        for role in ("north", "south", "workspace"):
            password = env["CLIENTOPS_" + role.upper() + "_PASSWORD"]
            if not re.fullmatch(r"[\w-]{32,128}", password):
                raise ValueError("Unexpected role password format")
            sql(
                "db",
                "clientops_owner",
                "postgres",
                f"CREATE ROLE clientops_{role} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{password}'",
            )
    for service, user, name, table in DATABASES:
        dest = "verify_" + uuid4().hex if drill else name
        if drill or not sql(
            service, user, "postgres", f"SELECT 1 FROM pg_database WHERE datname='{dest}'"
        ):
            pg(service, "createdb", "-U", user, "-T", "template0", dest)
        try:
            pg(
                service,
                "pg_restore",
                "-U",
                user,
                "--single-transaction",
                "-d",
                dest,
                data=decode(name),
            )
            count = sql(service, user, dest, f"SELECT count(*) FROM {table}")
            print("Verified", name, table, count)
        finally:
            if drill:
                pg(service, "dropdb", "-U", user, dest)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["backup", "drill", "recover"])
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    cipher = AESGCM(base64.urlsafe_b64decode((STATE / "backup.key").read_text().strip() + "="))
    if args.action == "recover" and not args.archive:
        parser.error("Recovery requires --archive")
    folder = args.archive or backup(cipher)
    if args.action != "backup":
        restore(cipher, folder, args.action == "drill")


if __name__ == "__main__":
    main()
