"""Update existing local realms without recreating the identity database."""

import json
import os
from pathlib import Path

import httpx

from .dbconfig import credential, setting


def main():
    realm = json.loads(
        (Path(__file__).resolve().parents[1] / "security/clientops-realm.json").read_text()
    )
    settings = {
        k: realm[k]
        for k in (
            "registrationAllowed",
            "resetPasswordAllowed",
            "verifyEmail",
            "duplicateEmailsAllowed",
            "smtpServer",
        )
    }
    with httpx.Client(
        base_url=f"http://127.0.0.1:{int(setting('KEYCLOAK_PORT', '18080'))}",
        trust_env=False,
        timeout=20,
    ) as client:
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
        url = "/admin/realms/clientops"
        current = client.get(url).raise_for_status().json()
        if any(current.get(k) != v for k, v in settings.items()):
            client.put(url, json=settings).raise_for_status()
        if os.getenv("CLIENTOPS_REQUIRE_OTP") == "1":
            action = url + "/authentication/required-actions/CONFIGURE_TOTP"
            otp = client.get(action).raise_for_status().json()
            if not otp.get("enabled") or not otp.get("defaultAction"):
                client.put(
                    action, json=dict(otp, enabled=True, defaultAction=True)
                ).raise_for_status()
    print("Local account flows configured")


if __name__ == "__main__":
    main()
