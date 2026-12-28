"""Offline operator tools. Never exposed through the API."""

import argparse
import base64
import os
import re
import subprocess
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import create_engine, text

from .dbconfig import credential, engine
from .integrations import crypt

TABLES = """feedback_scores incident_feedback notice_reads notice_queue fix_reviews code_indexes
 telemetry_samples alert_channels telemetry_keys services applications alerts knowledge_chunks knowledge_docs
 draft_receipts approvals patches delegations memberships workspace_members team_invites users
 access_log integrations agent_runs events evidence hypotheses investigations incidents organizations tenants""".split()
NEXT = "CLIENTOPS_INTEGRATION_KEY_NEXT"
ARCHIVE = b"clientops-postgres-v1"


def erase(db, tenant, subject=None):
    if not re.fullmatch(r"org_[0-9a-f]{32}", tenant):
        raise ValueError("Only managed workspaces can be removed")
    args = dict(t=tenant, s=subject)
    if subject:
        member = db.execute(
            text("SELECT owner FROM workspace_members WHERE tenant=:t AND subject=:s FOR UPDATE"),
            args,
        ).one()
        if member.owner:
            raise ValueError("Transfer ownership or remove the organization first.")
        for table in ("delegations", "notice_reads", "workspace_members"):
            db.execute(text(f"DELETE FROM {table} WHERE tenant=:t AND subject=:s"), args)
        db.execute(
            text("DELETE FROM team_invites WHERE tenant=:t AND (subject=:s OR inviter=:s)"), args
        )
        db.execute(
            text("UPDATE users SET subject=:anon WHERE tenant=:t AND subject=:s"),
            dict(args, anon=str(uuid4())),
        )
        return 1
    actual = set(
        db.scalars(
            text("""SELECT table_name FROM information_schema.columns
        WHERE table_schema='public' AND column_name='tenant'""")
        )
    )
    if set(TABLES) != actual:
        raise RuntimeError("Review table coverage before deleting a workspace.")
    if not db.scalar(
        text("SELECT owner FROM workspace_members WHERE tenant=:t AND owner FOR UPDATE"), args
    ):
        raise ValueError("Missing workspace owner")
    return sum(
        db.execute(text(f"DELETE FROM {table} WHERE tenant=:t"), args).rowcount for table in TABLES
    )


def retain(db):
    return sum(
        db.execute(text(f"DELETE FROM {table} WHERE {predicate}")).rowcount
        for table, predicate in (
            ("telemetry_samples", "received_at<now()-interval '30 days'"),
            ("notice_queue", "delivered<now()-interval '30 days'"),
            ("team_invites", "accepted_at IS NULL AND expires_at<now()-interval '7 days'"),
            ("access_log", "at<now()-interval '365 days'"),
        )
    )


def rotate(db):
    if len(base64.urlsafe_b64decode(credential(NEXT) + "=")) != 32:
        raise ValueError("Replacement must be a 32-byte key.")
    if credential(NEXT) == credential("CLIENTOPS_INTEGRATION_KEY"):
        raise ValueError("Replacement key must be different.")
    count = 0
    for table in ("integrations", "alert_channels"):
        rows = db.execute(
            text(f"SELECT * FROM {table} WHERE sealed IS NOT NULL FOR UPDATE")
        ).mappings()
        for row in rows:
            tenant = row["tenant"]
            if table == "integrations":
                context = row["provider"]
                where = "id=:id"
            else:
                context = f"alert:{row['application_id']}:{row['environment']}:{row['source']}"
                where = (
                    "application_id=:application_id AND environment=:environment AND source=:source"
                )
            value = crypt(tenant, context, sealed=row["sealed"])
            sealed = crypt(tenant, context, data=value, key_name=NEXT)
            if crypt(tenant, context, sealed=sealed, key_name=NEXT) != value:
                raise RuntimeError("Replacement validation failed")
            count += db.execute(
                text(f"UPDATE {table} SET sealed=:sealed WHERE tenant=:tenant AND " + where),
                dict(row, sealed=sealed),
            ).rowcount
    return count


def pg(*args, data=None):
    return subprocess.run(
        ["docker", "compose", "exec", "-T", "db", *args],
        input=data,
        capture_output=True,
        check=True,
    ).stdout


def backup(key):
    raw = pg("pg_dump", "-U", "clientops_owner", "-Fc", "clientops")
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, raw, ARCHIVE)


def restore(blob, key, *, exercise=None):
    raw = AESGCM(key).decrypt(blob[:12], blob[12:], ARCHIVE)
    name = "clientops_restore_" + uuid4().hex
    pg("createdb", "-U", "clientops_owner", "-T", "template0", name)
    temp = create_engine(engine("owner").url.set(database=name), hide_parameters=True)
    try:
        pg("pg_restore", "-U", "clientops_owner", "--single-transaction", "-d", name, data=raw)
        with temp.begin() as db:
            print("Recovered incidents", db.scalar(text("SELECT count(*) FROM incidents")))
            if exercise:
                exercise(db)
        return name
    finally:
        temp.dispose()
        if exercise:
            pg("dropdb", "-U", "clientops_owner", name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=["retain", "rotate", "delete-account", "delete-org", "backup", "recover", "drill"],
    )
    parser.add_argument("--tenant")
    parser.add_argument("--subject")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--confirm")
    args = parser.parse_args()
    if args.action == "drill":
        key = os.urandom(32)
        restore(backup(key), key, exercise=lambda db: None)
        return
    if args.action in ("backup", "recover"):
        if not args.archive:
            parser.error("Provide --archive outside the repository.")
        if args.archive.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
            parser.error("Archive must be outside this repository.")
        key = base64.urlsafe_b64decode(credential("CLIENTOPS_BACKUP_KEY") + "=")
        if len(key) != 32 or key == base64.urlsafe_b64decode(
            credential("CLIENTOPS_INTEGRATION_KEY") + "="
        ):
            raise ValueError("Use an independent 32-byte backup key.")
        if args.action == "backup":
            data = backup(key)
            with args.archive.open("xb") as stream:
                stream.write(data)
        else:
            print("Restored into", restore(args.archive.read_bytes(), key))
        return
    with engine("owner").connect() as db:
        target = args.action
        if args.action.startswith("delete"):
            if not args.tenant or (args.action == "delete-account") != bool(args.subject):
                parser.error("Specify tenant and, for account deletion only, subject.")
            target += ":" + args.tenant + (":" + args.subject if args.subject else "")
            count = erase(db, args.tenant, args.subject)
        else:
            count = (rotate if args.action == "rotate" else retain)(db)
        if args.confirm == target:
            db.commit()
            print("Committed", count)
        else:
            db.rollback()
            print("Dry run rolled back", count)


if __name__ == "__main__":
    main()
