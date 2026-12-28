"""Read-only north repository verification. Does not print credentials or raw API bodies."""

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clientops.github import configuration  # noqa: E402


def main():
    config = configuration("north")
    if not config.get("GH_READ_TOKEN"):
        raise SystemExit(
            "Set north repository, environment and read token in the local configuration."
        )
    repo = config["GH_CONTEXT"]
    try:
        with httpx.Client(
            base_url=f"https://api.github.com/repos/{repo}/",
            trust_env=False,
            timeout=10,
            headers={
                "Authorization": "Bearer " + config["GH_READ_TOKEN"],
                "Accept": "application/vnd.github+json",
            },
        ) as api:
            meta = api.get(f"https://api.github.com/repos/{repo}").raise_for_status().json()
            if meta["full_name"].casefold() != repo.casefold():
                raise SystemExit("Repository mismatch.")
            print("Repository accessible:", repo)
            deployments = (
                api.get(
                    "deployments", params={"environment": config["GH_ENVIRONMENT"], "per_page": 1}
                )
                .raise_for_status()
                .json()
            )
            if deployments:
                api.get(
                    f"deployments/{int(deployments[0]['id'])}/statuses", params={"per_page": 1}
                ).raise_for_status()
                print("Deployment statuses accessible.")
            else:
                print("No deployments found in this environment.")
            commits = api.get("commits", params={"per_page": 1})
            if commits.status_code == 409:
                print("No commit history available (409).")
            else:
                sha = commits.raise_for_status().json()[0]["sha"]
                api.get("commits/" + sha).raise_for_status()
                print("Commit accessible:", sha)
    except httpx.HTTPStatusError as error:
        raise SystemExit(
            f"GitHub returned HTTP {error.response.status_code}. Check repository and permissions."
        ) from None
    except httpx.HTTPError:
        raise SystemExit("Unable to reach GitHub.") from None


if __name__ == "__main__":
    main()
