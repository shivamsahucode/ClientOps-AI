"""Provision the lab's read-only Grafana identity separately from agent execution."""

import httpx

from .dbconfig import credential, setting


def main():
    url = "http://127.0.0.1:" + str(int(setting("COMMERCE_GRAFANA_PORT", "13000")))
    login = "clientops-reader"
    password = credential("CLIENTOPS_VIEWER_PASSWORD")
    with httpx.Client(
        base_url=url, trust_env=False, auth=("admin", credential("COMMERCE_GRAFANA_PASSWORD"))
    ) as api:
        result = api.get("/api/users/lookup", params={"loginOrEmail": login})
        if result.status_code == 404:
            api.post(
                "/api/admin/users",
                json={
                    "login": login,
                    "name": "ClientOps reader",
                    "email": "reader@clientops.invalid",
                    "password": password,
                },
            ).raise_for_status()
        else:
            result.raise_for_status()
        user = api.get("/api/user", auth=(login, password)).raise_for_status().json()
        orgs = api.get("/api/user/orgs", auth=(login, password)).raise_for_status().json()
        if user["isGrafanaAdmin"] or len(orgs) != 1 or orgs[0]["role"] != "Viewer":
            raise RuntimeError("Expected a dedicated Viewer")
    print("Grafana viewer verified")


if __name__ == "__main__":
    main()
