"""Read GitHub state only for a previously issued draft receipt."""

import re
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException

from .dbconfig import credential
from .github import configuration, github_key


def observe(api, row, environment, reader=None):
    number = row.pr_number
    path = f"pulls/{number}"
    gaps = []

    def read(url, **params):
        headers = {}
        if reader and url.startswith(("commits/", "deployments")):
            headers["Authorization"] = "Bearer " + reader
        return api.get(url, params=params, headers=headers).raise_for_status()

    def listing(label, url, field=None, limit=100, **params):
        try:
            response = read(url, per_page=limit, **params)
            data = response.json()
            items = data[field] if field else data
            if limit > 1 and (
                "next" in response.links or (field and data.get("total_count", 0) > len(items))
            ):
                gaps.append(label)
            return items
        except httpx.HTTPError:
            gaps.append(label)
            return []

    pr = read(path).json()
    head = pr["head"]["sha"]
    merged = pr["merged"]
    state = (
        "merged"
        if merged
        else "closed"
        if pr["state"] == "closed"
        else "draft"
        if pr["draft"]
        else "open"
    )
    if not re.fullmatch("[0-9a-f]{40}", head) or pr["number"] != number:
        raise ValueError
    previous = row.lifecycle or {}
    invalid = bool(
        previous.get("invalidated")
        or head != row.head_sha
        or pr["base"]["ref"] != "main"
        or pr["head"]["ref"] != "clientops/" + row.patch_id
    )
    votes = {}
    comments = []
    for label, url, anchor in [
        ("reviews", path + "/reviews", "pullrequestreview-"),
        ("inline", path + "/comments", "discussion_r"),
        ("discussion", f"issues/{number}/comments", "issuecomment-"),
    ]:
        for item in listing(label, url):
            author = (item.get("user") or {}).get("login", "deleted")
            if label == "reviews":
                vote = item["state"]
                if vote in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
                    votes[author] = "stale" if item["commit_id"] != head else vote.lower()
            if item.get("body"):
                comments.append(
                    dict(author=author, anchor=anchor + str(int(item["id"])), kind=label)
                )
    review = (
        "unknown"
        if "reviews" in gaps
        else "changes_requested"
        if "changes_requested" in votes.values()
        else "approved"
        if "approved" in votes.values()
        else "pending"
    )
    checks = listing("checks", f"commits/{head}/check-runs", "check_runs")
    statuses = listing("statuses", f"commits/{head}/status", "statuses")
    results = [c.get("conclusion") or "pending" for c in checks] + [s["state"] for s in statuses]
    ci = (
        "failed"
        if any(
            v not in ("success", "neutral", "skipped", "pending", "in_progress", "queued")
            for v in results
        )
        else "unknown"
        if {"checks", "statuses"}.intersection(gaps)
        else "pending"
        if any(v in ("pending", "in_progress", "queued") for v in results)
        else "passed"
        if "success" in results
        else "no_runs"
    )
    merge = pr["merge_commit_sha"] if merged else None
    deployment = "awaiting_merge"
    target = None
    if merged:
        if not re.fullmatch("[0-9a-f]{40}", merge):
            raise ValueError
        deployment = "awaiting_deployment"
        latest = listing("deployments", "deployments", limit=1, environment=environment)
        if latest and latest[0]["sha"] == merge and latest[0]["environment"] == environment:
            ident = int(latest[0]["id"])
            updates = listing("deployments", f"deployments/{ident}/statuses", limit=1)
            deployment = updates[0]["state"] if updates else "pending"
            if (
                deployment == "success"
                and not invalid
                and review == "approved"
                and ci in ("passed", "no_runs")
            ):
                target = f"{environment}/{ident}/{int(updates[0]['id'])}/{merge}"
        if "deployments" in gaps:
            deployment = "unknown"
    latest_pr = read(path).json()
    if (
        latest_pr["updated_at"] != pr["updated_at"]
        or latest_pr["head"]["sha"] != head
        or latest_pr["base"]["ref"] != pr["base"]["ref"]
    ):
        raise HTTPException(409, "PR changed during refresh. Retry.")
    verification = (
        previous.get("verification") if target and target == previous.get("target") else None
    )
    return dict(
        state=state,
        head=head,
        invalidated=invalid,
        review=review,
        votes=votes,
        comments=comments,
        ci=ci,
        environment=environment,
        deployment=deployment,
        merge=merge,
        target=target,
        verification=verification,
        gaps=gaps,
        checked=datetime.now(timezone.utc).isoformat(),
    )


def sync(tenant, row, settings, publisher):
    config = configuration(tenant) if not settings else {}
    repo = settings["repository"] if settings else config.get("GH_CONTEXT")
    if repo != row.repository or not re.fullmatch(r"[\w-]+/[\w][\w.-]*", repo):
        raise HTTPException(409, "Configure the repository on this draft receipt.")
    environment = settings["environment"] if settings else config["GH_ENVIRONMENT"]
    try:
        reader = settings["token"] if settings else config["GH_READ_TOKEN"]
        if publisher:
            token = (
                settings.get("publisher")
                if settings
                else credential(github_key(tenant, "PR_TOKEN"))
            )
        else:
            token = reader
        if not token:
            raise RuntimeError
    except RuntimeError:
        raise HTTPException(409, "GitHub credential unavailable.") from None
    try:
        with httpx.Client(
            base_url=f"https://api.github.com/repos/{repo}/",
            trust_env=False,
            timeout=5,
            headers={"Authorization": "Bearer " + token},
        ) as api:
            return observe(api, row, environment, reader)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            502,
            f"GitHub HTTP {exc.response.status_code}. Check Pull requests read permission and API limits.",
        ) from None
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError, IndexError):
        raise HTTPException(502, "Incomplete GitHub response. Retry refresh.") from None
