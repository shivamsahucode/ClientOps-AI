"""Publish only a reviewed checkout edit on a new GitHub ref, never update an existing ref."""

import re

import httpx

from .dbconfig import credential, setting
from .github import github_key
from .remediation import APP


class PublicationError(Exception):
    pass


def require(condition):
    if not condition:
        raise PublicationError(
            "GitHub state changed. Inspect the base, candidate branch and pull request."
        )


def sha(value):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{40}", value))
    return value


def publish(binding, content, tenant="north", settings=None):
    repo = binding["repository"]
    require(
        repo == (settings["repository"] if settings else setting(github_key(tenant, "REPO")))
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*", repo)
    )
    try:
        token = (
            settings.get("publisher") if settings else credential(github_key(tenant, "PR_TOKEN"))
        )
        if not token:
            raise RuntimeError
    except RuntimeError:
        raise PublicationError(
            "Configure the separate GitHub publisher credential and retry."
        ) from None
    try:
        with httpx.Client(
            base_url=f"https://api.github.com/repos/{repo}/",
            trust_env=False,
            timeout=6,
            headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"},
        ) as api:
            return create_draft(api, binding, content)
    except httpx.HTTPStatusError as error:
        raise PublicationError(
            f"GitHub returned HTTP {error.response.status_code}. Check permissions, draft support and branch state."
        ) from None
    except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError, IndexError):
        raise PublicationError(
            "Could not confirm GitHub publication. Retry to reconcile the branch and draft."
        ) from None


def create_draft(api, binding, content):
    repo = binding["repository"]
    branch = "clientops/" + binding["patch_id"]
    revision = sha(binding["base_revision"])

    def get(path, **params):
        return api.get(path, params=params).raise_for_status().json()

    def post(path, **data):
        return api.post(path, json=data).raise_for_status().json()

    def check_main():
        require(get("git/ref/heads/main")["object"]["sha"] == revision)

    metadata = get(f"https://api.github.com/repos/{repo}")
    require(
        metadata["private"] is True
        and metadata["full_name"] == repo
        and metadata["default_branch"] == "main"
    )
    check_main()
    base = sha(get("git/commits/" + revision)["tree"]["sha"])
    tree = sha(
        post(
            "git/trees",
            base_tree=base,
            tree=[{"path": APP, "mode": "100644", "type": "blob", "content": content}],
        )["sha"]
    )
    require(tree != base)
    # A previous attempt may have created the branch or PR before losing its response.
    path = "git/ref/heads/" + branch
    existing = api.get(path)
    title = "ClientOps: verified checkout fix " + binding["digest"][:12]
    pulls = get("pulls", state="all", head=repo.split("/")[0] + ":" + branch)
    if existing.status_code == 404:
        require(not pulls)
        head = sha(
            post("git/commits", message=title + " [skip ci]", tree=tree, parents=[revision])["sha"]
        )
        post("git/refs", ref="refs/heads/" + branch, sha=head)
    else:
        head = sha(existing.raise_for_status().json()["object"]["sha"])
    commit = get("git/commits/" + head)
    require(commit["tree"]["sha"] == tree and [p["sha"] for p in commit["parents"]] == [revision])
    check_main()
    require(get(path)["object"]["sha"] == head)
    if pulls:
        require(len(pulls) == 1)
        pr = pulls[0]
    else:
        pr = post(
            "pulls",
            title=title,
            head=branch,
            base="main",
            draft=True,
            body="Verified in the isolated ClientOps checkout lab. Human code review required.\n\nPatch SHA-256: "
            + binding["digest"],
        )
    require(
        pr["draft"] is True
        and pr["state"] == "open"
        and pr["head"]["sha"] == head
        and pr["head"]["ref"] == branch
        and pr["head"]["repo"]["full_name"] == repo
        and pr["base"]["ref"] == "main"
        and pr["base"]["sha"] == revision
        and type(pr["number"]) is int
        and pr["number"] > 0
    )
    return head, pr["number"]
