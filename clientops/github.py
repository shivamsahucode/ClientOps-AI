"""Read-only GitHub context for a tenant-verified checkout event."""

import asyncio
import os
import re
from datetime import datetime, timezone

import httpx

SHA = re.compile("[a-f0-9]{40}")
PREFIX = "CLIENTOPS_NORTH_GITHUB_"
KEYS = tuple(PREFIX + k for k in ("REPO", "ENVIRONMENT", "TOKEN", "TOKEN_FILE"))


def github_key(tenant, suffix):
    if not re.fullmatch(r"north|org_[0-9a-f]{32}", tenant):
        raise RuntimeError("Invalid GitHub workspace")
    return f"CLIENTOPS_{tenant.upper()}_GITHUB_{suffix}"


def configuration(tenant):
    if not re.fullmatch(r"north|org_[0-9a-f]{32}", tenant):
        return {}
    prefix = github_key(tenant, "")
    from dotenv import dotenv_values

    from .dbconfig import ENV, credential

    values = dotenv_values(ENV)

    def read(name):
        key = prefix + name
        return os.getenv(key, values.get(key)) or ""

    repo = read("REPO")
    if not repo:
        return {}
    environment = read("ENVIRONMENT")
    if (
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", repo)
        or repo.split("/")[1] in (".", "..")
        or not re.fullmatch("[A-Za-z0-9_./ -]{1,80}", environment)
    ):
        return {"GH_CONTEXT": "invalid"}
    try:
        token = (
            credential(prefix + "TOKEN")
            if read("TOKEN") or os.getenv(prefix + "TOKEN_FILE")
            else ""
        )
    except RuntimeError:
        return {"GH_CONTEXT": "invalid"}
    if not token:
        return {"GH_CONTEXT": "unauthenticated"}
    return {"GH_CONTEXT": repo, "GH_ENVIRONMENT": environment, "GH_READ_TOKEN": token}


def instant(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Expected timezone")
    return dt


async def history(client, environment, at, revision):
    async def get(path, **params):
        response = await client.get(path, params=params)
        response.raise_for_status()
        return response.json()

    deployments = await get("deployments", environment=environment, per_page=10)

    async def status(d):
        ident = int(d["id"])
        if (
            d["environment"] != environment
            or not SHA.fullmatch(d["sha"])
            or instant(d["created_at"]) > at
        ):
            return None
        statuses = await get(f"deployments/{ident}/statuses", per_page=20)
        before = [
            (instant(s["created_at"]), s["state"])
            for s in statuses
            if instant(s["created_at"]) <= at
        ]
        if not before:
            return None
        when, state = max(before)
        if state not in {
            "success",
            "failure",
            "error",
            "inactive",
            "pending",
            "queued",
            "in_progress",
        }:
            return None
        return when, ident, state, d["sha"]

    results = await asyncio.gather(*(status(d) for d in deployments[:5]))
    recent = sorted((r for r in results if r), reverse=True)
    rows = []
    for i, (when, ident, state, sha) in enumerate(recent[:3]):
        match = " · matches build SHA" if sha == revision else ""
        rows.append(
            (
                f"github_deploy_{i}",
                f"GitHub · {environment} deployment #{ident} · {state} at {when.isoformat()} · {sha}{match}",
            )
        )
    if not rows:
        rows.append(
            (
                "github_history",
                "GitHub · No matching deployment status in the sampled history before checkout.",
            )
        )
    if not revision:
        rows.append(
            (
                "github_unlinked",
                "GitHub · No build commit supplied. Deployment timing alone cannot identify the running code.",
            )
        )
        return rows
    successes = [sha for _, _, state, sha in recent if state == "success"]
    previous = next((sha for sha in successes if sha != revision), None)
    if previous and successes[0] == revision:
        target = f"compare/{previous}...{revision}"
        label = "Comparison"
    else:
        target = f"commits/{revision}"
        label = "Commit"
    try:
        change = await get(target)
    except httpx.HTTPError:
        rows.append(("github_code_unavailable", "GitHub · Unable to read changes for this build."))
        return rows
    if label == "Commit" and change["sha"] != revision:
        raise ValueError("Commit mismatch")
    files = change["files"]
    paths = []
    for file in files[:5]:
        path = re.sub(r"[^A-Za-z0-9_./-]", "?", file["filename"])[:42]
        paths.append(f"{path} (+{int(file['additions'])}/-{int(file['deletions'])})")
    link = (
        "https://github.com/"
        + client.base_url.path.removeprefix("/repos/").rstrip("/")
        + "/"
        + target.replace("commits/", "commit/")
    )
    rows.append(
        ("github_code", f"GitHub · {label} · {link} · File sample: " + (", ".join(paths) or "none"))
    )
    return rows


async def lookup(at, revision):
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GH_READ_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    async with httpx.AsyncClient(
        base_url="https://api.github.com/repos/" + os.environ["GH_CONTEXT"] + "/",
        headers=headers,
        trust_env=False,
        timeout=3,
    ) as client:
        return await asyncio.wait_for(
            history(client, os.environ["GH_ENVIRONMENT"], at, revision), 5
        )


def context(tenant, timestamp, revision, row):
    if not re.fullmatch(r"north|org_[0-9a-f]{32}", tenant):
        return []
    repo = os.getenv("GH_CONTEXT")
    if not repo:
        return [row("github_disabled", f"GitHub · No repository configured for {tenant}.")]
    if repo == "unauthenticated":
        return [row("github_auth", "GitHub · Private history requires a read-only credential.")]
    try:
        if repo == "invalid":
            raise ValueError("Configuration")
        at = datetime.fromtimestamp(int(timestamp) / 1e9, timezone.utc)
        sha = revision if isinstance(revision, str) and SHA.fullmatch(revision) else None
        return [row(k, v[:500]) for k, v in asyncio.run(lookup(at, sha))]
    except (
        httpx.HTTPError,
        TimeoutError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
        AttributeError,
    ):
        return [
            row(
                "github_unavailable",
                "GitHub · History unavailable. Check repository access, configuration and API limits.",
            )
        ]
