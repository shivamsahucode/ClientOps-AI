"""Workspace-bound encrypted connections. No credentials in API responses."""

import base64
import json
import os
import re
from typing import Annotated, Literal

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Depends, HTTPException, Request
from sqlalchemy import text

from .dbconfig import credential, engine, setting
from .github import configuration

Provider = Literal["github", "prometheus", "loki", "tempo"]
PROVIDERS = ("github", "prometheus", "loki", "tempo")


def crypt(tenant, provider, *, data=None, sealed=None, key_name="CLIENTOPS_INTEGRATION_KEY"):
    try:
        key = base64.urlsafe_b64decode(credential(key_name) + "=")
        cipher = AESGCM(key)
        aad = f"{tenant}:{provider}".encode()
        if sealed is None:
            nonce = os.urandom(12)
            return nonce + cipher.encrypt(nonce, json.dumps(data).encode(), aad)
        raw = bytes(sealed)
        return json.loads(cipher.decrypt(raw[:12], raw[12:], aad))
    except (InvalidTag, ValueError, RuntimeError):
        raise RuntimeError("Integration key unavailable or incorrect") from None


def endpoints(tenant, provider):
    if provider == "github":
        return []
    allowed = setting(f"CLIENTOPS_{tenant.upper()}_{provider.upper()}_URLS", "-")
    return [
        s
        for s in allowed.split(",")
        if re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9_-]+)*", s)
    ]


def read(db, tenant, provider, lock=""):
    row = db.execute(
        text(
            """SELECT enabled,sealed,health,checked_at FROM integrations
        WHERE tenant=:t AND provider=:p AND name='dashboard' """
            + lock
        ),
        dict(t=tenant, p=provider),
    ).first()
    if not row:
        return None, None
    if not row.enabled:
        return row, {}
    if row.sealed is None:
        return row, None
    return row, crypt(tenant, provider, sealed=row.sealed)


def github_settings(db, tenant):
    _, data = read(db, tenant, "github", "FOR SHARE")
    if data == {}:
        raise HTTPException(409, "GitHub is disconnected.")
    return data


def route(tenant, provider, data):
    if data == {}:
        return {"disabled": True}
    if not data or data["endpoint"] == "lab":
        return {"lab": True}
    if data["endpoint"] not in endpoints(tenant, provider):
        raise RuntimeError("Endpoint no longer allowed")
    return data


def agent_settings(tenant, source):
    # Agent processes have their own lifetime and cannot reuse API connections.
    pool = engine("north" if tenant == "north" else "workspace")
    try:
        with pool.begin() as db:
            db.execute(text("SELECT set_config('clientops.tenant',:t,true)"), dict(t=tenant))
            providers = ("loki",) if source == "deploy" else ("tempo", "prometheus")
            routes = {p: route(tenant, p, read(db, tenant, p)[1]) for p in providers}
            env = {"CLIENTOPS_ROUTES": json.dumps(routes)}
            if source == "deploy":
                _, data = read(db, tenant, "github")
                if data is None:
                    env.update(configuration(tenant))
                elif data:
                    env.update(
                        GH_CONTEXT=data["repository"],
                        GH_ENVIRONMENT=data["environment"],
                        GH_READ_TOKEN=data["token"],
                    )
            return env
    finally:
        pool.dispose()


def validate(tenant, provider, data):
    def matches(name, pattern):
        return isinstance(data.get(name), str) and re.fullmatch(pattern, data[name])

    token = r"[!-~]{1,2048}"
    if provider == "github":
        valid = (
            set(data) <= {"repository", "environment", "token", "publisher"}
            and matches(
                "repository", r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}"
            )
            and matches("environment", r"[A-Za-z0-9_./ -]{1,80}")
            and matches("token", token)
            and (
                "publisher" not in data
                or (matches("publisher", token) and data["publisher"] != data["token"])
            )
        )
    else:
        valid = data == {"endpoint": "lab"} or (
            set(data) == {"endpoint", "token"}
            and data["endpoint"] in endpoints(tenant, provider)
            and matches("token", token)
        )
    if not valid:
        raise HTTPException(422, "Check the provider settings and use separate GitHub tokens.")


def check(tenant, provider, data):
    from .live import telemetry_get

    try:
        if provider == "github":
            cfg = (
                configuration(tenant)
                if data is None
                else {"GH_CONTEXT": data["repository"], "GH_READ_TOKEN": data["token"]}
            )
            if not cfg.get("GH_READ_TOKEN"):
                return "unconfigured"
            repo = cfg["GH_CONTEXT"]
            with httpx.Client(
                base_url=f"https://api.github.com/repos/{repo}/",
                headers={"Authorization": "Bearer " + cfg["GH_READ_TOKEN"]},
                trust_env=False,
                timeout=4,
            ) as api:
                if (
                    api.get(f"https://api.github.com/repos/{repo}")
                    .raise_for_status()
                    .json()["full_name"]
                    != repo
                ):
                    return "failed"
                for path in ("commits", "deployments"):
                    if not isinstance(
                        api.get(path, params={"per_page": 1}).raise_for_status().json(), list
                    ):
                        return "failed"
        else:
            path, params = {
                "prometheus": ("api/v1/query", {"query": "vector(1)"}),
                "loki": ("loki/api/v1/labels", {}),
                "tempo": ("api/search", {"limit": 1}),
            }[provider]
            doc = (
                telemetry_get(provider, path, route(tenant, provider, data), params=params)
                .raise_for_status()
                .json()
            )
            if (
                not isinstance(doc, dict)
                or (provider == "tempo" and not ("metrics" in doc or "traces" in doc))
                or (provider != "tempo" and doc.get("status") != "success")
            ):
                return "failed"
        return "healthy"
    except (RuntimeError, httpx.HTTPError, ValueError, KeyError, TypeError):
        return "failed"


def register_integrations(app, identity, store):
    @app.get("/integrations")
    def connections(tenant: Annotated[str, Depends(identity)]):
        result = []
        with store.connection(tenant) as db:
            for provider in PROVIDERS:
                row, data = read(db, tenant, provider)
                public = {
                    k: v
                    for k, v in (data or {}).items()
                    if k in ("repository", "environment", "endpoint")
                }
                result.append(
                    dict(
                        provider=provider,
                        mode="default" if data is None else "connected" if data else "disconnected",
                        health=row.health if row else None,
                        checked_at=row.checked_at if row else None,
                        endpoints=endpoints(tenant, provider),
                        publisher=bool(data and data.get("publisher")),
                        **public,
                    )
                )
        return result

    @app.post("/integrations/{provider}/{operation}")
    def manage_connection(
        request: Request,
        provider: Provider,
        operation: Literal["save", "disconnect", "test"],
        tenant: Annotated[str, Depends(identity)],
        data: dict,
    ):
        args = dict(t=tenant, p=provider)
        with store.connection(tenant) as db:
            if operation == "test":
                row, config = read(db, tenant, provider, "FOR UPDATE")
                if config == {}:
                    raise HTTPException(409, "Connection disabled.")
                health = check(tenant, provider, config)
                if not row:
                    db.execute(
                        text("""INSERT INTO integrations(tenant,provider,name,enabled)
                        VALUES(:t,:p,'dashboard',true) ON CONFLICT DO NOTHING"""),
                        args,
                    )
                db.execute(
                    text("""UPDATE integrations SET health=:h,checked_at=now()
                        WHERE tenant=:t AND provider=:p AND name='dashboard' AND enabled
                        AND sealed IS NOT DISTINCT FROM CAST(:old AS bytea)"""),
                    dict(**args, h=health, old=row.sealed if row else None),
                )
            else:
                enabled = operation == "save"
                if enabled:
                    validate(tenant, provider, data)
                sealed = crypt(tenant, provider, data=data) if enabled else None
                db.execute(
                    text("""INSERT INTO integrations(tenant,provider,name,enabled,sealed)
                    VALUES(:t,:p,'dashboard',:e,:s) ON CONFLICT(tenant,provider,name)
                    DO UPDATE SET enabled=:e,sealed=:s,health=NULL,checked_at=NULL"""),
                    dict(**args, e=enabled, s=sealed),
                )
                health = "saved" if enabled else "disconnected"
            db.execute(
                text("""INSERT INTO access_log(tenant,subject,action,outcome)
                VALUES(:t,:u,:a,'allow')"""),
                dict(
                    t=tenant,
                    u=request.state.principal[0],
                    a=f"integration:{provider}:{operation}:{health}",
                ),
            )
        return {"status": health}
