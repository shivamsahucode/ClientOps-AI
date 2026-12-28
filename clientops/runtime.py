import argparse
import os
import re
import secrets
import subprocess
import sys
import time
from contextlib import contextmanager, nullcontext

import httpx
import uvicorn

from .agent import ROLES
from .api import build
from .store import Store
from .workflow import AgentClient


@contextmanager
def agents_at(base_port, *, secure=False):
    children = []
    configs = {}
    try:
        for i, role in enumerate(ROLES):
            port = base_port + i
            token = secrets.token_urlsafe(32)
            # Pass only what is needed for Python and the local role, not customer or model keys.
            env = {
                k: os.environ[k]
                for k in (
                    "PATH",
                    "SYSTEMROOT",
                    "WINDIR",
                    "TEMP",
                    "TMP",
                    "TMPDIR",
                    "HOME",
                    "USERPROFILE",
                    "LANG",
                )
                if k in os.environ
            }
            if role in ("diagnostics", "changes"):
                for name in (
                    "CLIENTOPS_DB_PORT",
                    "CLIENTOPS_INTEGRATION_KEY",
                    "CLIENTOPS_DB_HOST",
                    "CLIENTOPS_INTEGRATION_KEY_FILE",
                    "CLIENTOPS_WORKSPACE_PASSWORD",
                    "CLIENTOPS_NORTH_PASSWORD",
                    "CLIENTOPS_WORKSPACE_PASSWORD_FILE",
                    "CLIENTOPS_NORTH_PASSWORD_FILE",
                    "CLIENTOPS_VIEWER_PASSWORD_FILE",
                    "CLIENTOPS_VIEWER_PASSWORD",
                    "COMMERCE_GRAFANA_PORT",
                ):
                    if name in os.environ:
                        env[name] = os.environ[name]
                env.update(
                    {
                        k: v
                        for k, v in os.environ.items()
                        if re.fullmatch(
                            r"CLIENTOPS_(NORTH|ORG_[0-9A-F]{32})_(PROMETHEUS|LOKI|TEMPO)_URLS", k
                        )
                    }
                )
            if role == "changes":
                from .github import KEYS

                env.update(
                    {
                        k: v
                        for k, v in os.environ.items()
                        if k in KEYS
                        or re.fullmatch(
                            r"CLIENTOPS_ORG_[A-F0-9]{32}_GITHUB_(REPO|ENVIRONMENT|TOKEN|TOKEN_FILE)",
                            k,
                        )
                    }
                )
            if secure:
                from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

                token = Ed25519PrivateKey.generate()
                env["CLIENTOPS_AGENT_PUBLIC"] = token.public_key().public_bytes_raw().hex()
            else:
                env["CLIENTOPS_AGENT_TOKEN"] = token
            env["CLIENTOPS_WATCH_PARENT"] = "1"
            children.append(
                subprocess.Popen(
                    [sys.executable, "-m", "clientops.agent", role, str(port)],
                    env=env,
                    stdin=subprocess.PIPE,
                )
            )
            configs[role] = (f"http://127.0.0.1:{port}", token)
        with httpx.Client(timeout=1, trust_env=False) as client:
            for (base, _), child in zip(configs.values(), children, strict=True):
                deadline = time.monotonic() + 20
                while True:
                    if child.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError(f"Agent at {base} did not start")
                    try:
                        if client.get(base + "/.well-known/agent-card.json").status_code == 200:
                            break
                    except httpx.RequestError:
                        pass
                    time.sleep(0.1)
        yield configs
    finally:
        for child in children:
            child.stdin.close()
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=4)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main():
    parser = argparse.ArgumentParser(description="Run the ClientOps synthetic demo on loopback")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--agent-port", type=int, default=8110)
    storage = parser.add_mutually_exclusive_group()
    storage.add_argument("--db", default="clientops.sqlite3")
    storage.add_argument("--postgres", action="store_true")
    storage.add_argument(
        "--temporal", action="store_true", help="Use PostgreSQL and an independent Temporal worker"
    )
    args = parser.parse_args()
    secure = args.postgres or args.temporal
    security = None
    if secure:
        from .access import Access
        from .postgres import PostgresStore

        store = PostgresStore()
        security = Access(store)
    else:
        store = Store(args.db)
    tokens = {} if secure else {tenant: secrets.token_urlsafe(32) for tenant in ("north", "south")}
    with (
        nullcontext(None) if args.temporal else agents_at(args.agent_port, secure=secure) as configs
    ):
        print(f"Console: http://127.0.0.1:{args.port}/   API: /docs", flush=True)
        if not secure:
            print("Development-only bearer tokens, valid until this process exits:", flush=True)
        for tenant, token in tokens.items():
            print(f"  {tenant}: {token}", flush=True)
        uvicorn.run(
            build(
                store,
                AgentClient(configs) if configs else None,
                tokens,
                temporal=args.temporal,
                security=security,
            ),
            host="0.0.0.0"
            if secure and os.getenv("CLIENTOPS_PUBLIC_ORIGIN", "").startswith("https://")
            else "127.0.0.1",
            port=args.port,
            access_log=False,
        )


if __name__ == "__main__":
    main()
