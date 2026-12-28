"""Run only on a disposable loopback pilot. Never uses the bootstrap user's password."""

import argparse
import json
import secrets
import subprocess
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "deploy/state"
COMPOSE = ["docker", "compose", "--env-file", "deploy/state/env", "-f", "deploy/compose.yaml"]
MANAGE = """
import httpx,json,sys
from uuid import UUID
data=json.load(sys.stdin)
with httpx.Client(base_url="http://keycloak:8080",trust_env=False,timeout=15) as client:
    auth=client.post("/realms/master/protocol/openid-connect/token",data=dict(client_id="admin-cli",grant_type="password",username="clientops-admin",password=data["admin"])).raise_for_status().json()
    client.headers["Authorization"]="Bearer "+auth["access_token"]
    users="/admin/realms/clientops/users"
    name=data["name"]
    if "id" in data:
        path=users+"/"+str(UUID(data["id"]))
        if client.get(path).raise_for_status().json()["username"]!=name:
            raise RuntimeError("Test identity changed")
        client.delete(path).raise_for_status()
    else:
        r=client.post(users,json=dict(username=name,email=name+"@example.test",emailVerified=True,firstName="Pilot",lastName="Test",enabled=True,requiredActions=["CONFIGURE_TOTP"],credentials=[dict(type="password",temporary=False,value=data["password"])]))
        r.raise_for_status()
        print(UUID(r.headers["location"].split("/")[-1]))
"""


def manage(data):
    return subprocess.check_output(
        COMPOSE + ["exec", "-T", "api", "python", "-c", MANAGE],
        input=json.dumps(data),
        text=True,
        cwd=ROOT,
    ).strip()


def main():
    env = dict(
        line.split("=", 1) for line in (STATE / "env").read_text().splitlines() if "=" in line
    )
    origin = env["CLIENTOPS_PUBLIC_ORIGIN"]
    if origin != "https://127.0.0.1:18443" or env["BIND_ADDRESS"] != "127.0.0.1":
        raise RuntimeError("Only run against the local pilot test profile")
    import ssl

    with httpx.Client(
        base_url=origin,
        verify=ssl.create_default_context(cafile=str(STATE / "tls/fullchain.pem")),
        trust_env=False,
    ) as client:
        assert client.get("/health").json()["authentication"] == "oidc"
        assert client.get("/dashboard").status_code == 401
        assert client.get("/admin/").status_code == 404
        assert (
            client.get("/realms/clientops/.well-known/openid-configuration").json()["issuer"]
            == origin + "/realms/clientops"
        )
    parser = argparse.ArgumentParser()
    parser.add_argument("--launch", action="store_true")
    parser.add_argument("--observations", type=Path)
    parser.add_argument("--users", type=int, choices=range(1, 9), default=2)
    parser.add_argument("--rounds", type=int, default=0)
    parser.add_argument("--batches", type=int, default=1)
    parser.add_argument("--pause", type=int, default=2)
    parser.add_argument("--recovery", action="store_true")
    args = parser.parse_args()
    if args.launch and (args.observations or args.rounds):
        parser.error("Run launch tests separately")
    if not 0 <= args.rounds <= 1000 or not 0 <= args.pause <= 300:
        parser.error("Use 0-1000 rounds and 0-300 seconds between rounds")
    if args.recovery and (not args.rounds or env.get("WORKER_REPLICAS", "1") != "1"):
        parser.error("Recovery requires a single-worker test pilot and positive rounds")
    if not 1 <= args.batches <= 1000 or (args.batches > 1 and not args.rounds):
        parser.error("Use 1-1000 batches with positive rounds for soak testing")
    for batch in range(args.batches):
        print("Starting batch", batch + 1, flush=True)
        run_batch(args, env, origin)
        args.recovery = False


def run_batch(args, env, origin):
    users = []
    try:
        for _ in range(2 if args.launch else args.users if args.rounds else 1):
            user = dict(name="pilot-test-" + uuid4().hex, password=secrets.token_urlsafe(32))
            ident = manage(dict(user, admin=env["KC_ADMIN_PASSWORD"]))
            users.append((user, ident))
        subprocess.run(
            ["node", "frontend/selfhost-live.mjs"],
            cwd=ROOT,
            input=json.dumps(
                dict(
                    origin=origin,
                    launch=args.launch,
                    users=[u for u, _ in users],
                    observations=json.loads(args.observations.read_text())
                    if args.observations
                    else None,
                    rounds=args.rounds,
                    pause=args.pause,
                    recovery=args.recovery,
                )
            ),
            text=True,
            check=True,
            timeout=190 + args.rounds * (120 + args.pause),
        )
    finally:
        try:
            if args.recovery:
                subprocess.run(
                    COMPOSE + ["up", "-d", "--wait", "--no-deps", "--scale", "worker=1", "worker"],
                    cwd=ROOT,
                    check=True,
                )
        finally:
            for user, ident in users:
                manage(dict(name=user["name"], id=ident, admin=env["KC_ADMIN_PASSWORD"]))
                print("Removed temporary login")


if __name__ == "__main__":
    main()
