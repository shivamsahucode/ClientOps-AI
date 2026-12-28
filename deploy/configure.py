"""One-time configuration. No secrets are printed."""

import argparse
import ipaddress
import json
import os
import re
import secrets
import shutil
import ssl
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent


def configure(origin, email, address, certificate=None, key=None):
    parsed = urlsplit(origin)
    host = parsed.hostname or ""
    if (
        not re.fullmatch(r"https://[a-z0-9.-]+(?::[1-9]\d{0,4})?", origin)
        or not host
        or ".." in host
    ):
        raise ValueError("Use a lowercase HTTPS origin without a path.")
    port = parsed.port or 443
    if port == 443:
        origin = "https://" + host
    if not re.fullmatch(r"[a-zA-Z0-9._+-]+@[A-Za-z0-9.-]+\.[a-zA-Z]{2,}", email):
        raise ValueError("Provide the first operator's email address.")
    local = ipaddress.IPv4Address(address).is_loopback
    if bool(certificate) != bool(key) or (
        not certificate and (not local or host not in ("localhost", "127.0.0.1"))
    ):
        raise ValueError("Provide certificate and private key files for non-local deployments.")
    state = ROOT / "state"
    if state.exists():
        raise FileExistsError("Deployment state exists. Use upgrade instead.")
    authority = urlsplit(origin).netloc
    values = {
        k: secrets.token_urlsafe(32)
        for k in (
            "CLIENTOPS_NORTH_PASSWORD",
            "CLIENTOPS_SOUTH_PASSWORD",
            "CLIENTOPS_WORKSPACE_PASSWORD",
            "POSTGRES_PASSWORD",
            "KC_DB_PASSWORD",
            "KC_ADMIN_PASSWORD",
            "TEMPORAL_DB_PASSWORD",
            "CLIENTOPS_VIEWER_PASSWORD",
            "CLIENTOPS_INTEGRATION_KEY",
            "CLIENTOPS_FIRST_PASSWORD",
        )
    }
    values.update(
        CLIENTOPS_PUBLIC_ORIGIN=origin,
        PUBLIC_AUTHORITY=authority,
        BIND_ADDRESS=address,
        HTTPS_PORT=str(port),
        RELEASE="pilot",
    )
    realm = json.loads((ROOT.parent / "security/clientops-realm.json").read_text())
    realm.update(
        sslRequired="external",
        registrationAllowed=False,
        resetPasswordAllowed=False,
        smtpServer={},
        groups=[],
        users=[
            dict(
                username="pilot-owner",
                firstName="Workspace",
                lastName="Owner",
                email=email,
                emailVerified=True,
                enabled=True,
                requiredActions=["UPDATE_PASSWORD", "CONFIGURE_TOTP"],
                credentials=[
                    dict(type="password", temporary=True, value="$" + "{CLIENTOPS_FIRST_PASSWORD}")
                ],
            )
        ],
    )
    realm["clients"][0]["redirectUris"] = [origin + "/auth/callback"]
    proxy = (
        (ROOT / "nginx.conf")
        .read_text()
        .replace("@HOST@", host)
        .replace("@AUTHORITY@", authority)
        .replace("@PORT@", str(port))
    )
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".setup-") as root:
        tmp = Path(root) / "state"
        tmp.mkdir(mode=0o700)
        (tmp / "env").write_text("".join(f"{k}={v}\n" for k, v in values.items()))
        (tmp / "backup.key").write_text(secrets.token_urlsafe(32))
        (tmp / "realm.json").write_text(json.dumps(realm))
        (tmp / "realm.json").chmod(0o644)
        (tmp / "nginx.conf").write_text(proxy)
        tls = tmp / "tls"
        tls.mkdir()
        if certificate:
            shutil.copyfile(certificate, tls / "fullchain.pem")
            shutil.copyfile(key, tls / "key.pem")
        else:
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-newkey",
                    "rsa:3072",
                    "-nodes",
                    "-days",
                    "30",
                    "-subj",
                    "/CN=" + host,
                    "-addext",
                    "subjectAltName=DNS:localhost,IP:127.0.0.1",
                    "-keyout",
                    str(tls / "key.pem"),
                    "-out",
                    str(tls / "fullchain.pem"),
                ],
                check=True,
                stderr=subprocess.PIPE,
            )
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(
            tls / "fullchain.pem", tls / "key.pem", password=""
        )
        for name in ["env", "backup.key", "tls/key.pem"]:
            (tmp / name).chmod(0o600)
        tmp.rename(state)
    print(
        "Configured",
        origin,
        "for pilot-owner. Retrieve CLIENTOPS_FIRST_PASSWORD privately from deploy/state/env.",
    )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin")
    parser.add_argument("--email")
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--certificate")
    parser.add_argument("--key")
    args = parser.parse_args()
    origin = (
        args.origin
        or input("HTTPS origin [https://127.0.0.1:18443] ").strip()
        or "https://127.0.0.1:18443"
    )
    email = args.email or input("First administrator email ").strip()
    configure(origin, email, args.bind, args.certificate, args.key)


if __name__ == "__main__":
    main()
