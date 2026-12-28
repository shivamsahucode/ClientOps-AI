"""Provision only a disposable local Keycloak user for the browser MFA test."""

import json
import secrets
import subprocess
from uuid import UUID, uuid4

import httpx

from clientops.dbconfig import credential, setting


def main():
    root = f"http://127.0.0.1:{int(setting('KEYCLOAK_PORT', '18080'))}"
    name = "otp-demo-" + uuid4().hex
    password = secrets.token_urlsafe(32)
    with httpx.Client(base_url=root, trust_env=False, timeout=15) as client:
        token = (
            client.post(
                "/realms/master/protocol/openid-connect/token",
                data=dict(
                    client_id="admin-cli",
                    grant_type="password",
                    username="clientops-admin",
                    password=credential("KC_ADMIN_PASSWORD"),
                ),
            )
            .raise_for_status()
            .json()["access_token"]
        )
        client.headers["Authorization"] = "Bearer " + token
        users = "/admin/realms/clientops/users"
        result = client.post(
            users,
            json=dict(
                username=name,
                email=name + "@example.test",
                firstName="Security",
                lastName="Test",
                enabled=True,
                emailVerified=True,
                requiredActions=["CONFIGURE_TOTP"],
                credentials=[dict(type="password", temporary=False, value=password)],
            ),
        )
        result.raise_for_status()
        if result.status_code != 201:
            raise RuntimeError("No fixture was created")
        ident = UUID(result.headers["Location"].split("/")[-1])
        path = users + "/" + str(ident)
        try:
            subprocess.run(
                ["node", "frontend/mfa-live.mjs"],
                input=json.dumps(dict(name=name, password=password, root=root)),
                text=True,
                timeout=125,
                check=True,
            )
        finally:
            if client.get(path).raise_for_status().json()["username"] == name:
                client.delete(path).raise_for_status()
                print("Removed temporary OTP test identity")


if __name__ == "__main__":
    main()
