# GitHub evidence for north

The Changes agent runs read-only GitHub REST requests through its scoped MCP tool. It queries GitHub only after a north checkout configuration event passes tenant and trace checks in Loki. South, sample cases and missing configuration events bypass this integration.

## Configure access

Set the following in the ignored project .env file, substituting your repository and exact deployment environment.

    CLIENTOPS_NORTH_GITHUB_REPO=OWNER/REPOSITORY
    CLIENTOPS_NORTH_GITHUB_ENVIRONMENT=production

Create a [fine-grained token](https://github.com/settings/personal-access-tokens/new) restricted to that repository. Select read-only [Contents](https://docs.github.com/en/rest/commits/commits) and [Deployments](https://docs.github.com/en/rest/deployments/deployments). Store the token locally as CLIENTOPS_NORTH_GITHUB_TOKEN in .env or set the worker process environment variable CLIENTOPS_NORTH_GITHUB_TOKEN_FILE to a private mounted file before startup. Never send the token in chat, tickets or source control. The local worker processes share filesystem privileges.

    .\.venv\Scripts\python.exe scripts\check_github.py

The check queries repository metadata, deployment and commit access. An empty repository has no changes to review. GitHub Deployments records and their statuses must already exist for the selected environment. A Git push alone does not supply those records.

## Identify a build

For a clean checkout of an existing commit available on GitHub, run these PowerShell commands from the project directory. Omit the SHA for an uncommitted build. The supplied SHA is an operator assertion.

    if (git status --porcelain) { throw 'Use a clean tree.' }
    $env:COMMERCE_GIT_SHA = git rev-parse --verify HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Missing Git commit.' }
    docker compose -f compose.commerce.yaml build gateway
    docker compose -f compose.commerce.yaml up -d --wait
    Remove-Item Env:COMMERCE_GIT_SHA

Generate a new north checkout and follow the [live trace guide](live.md). Existing traces retain their original build metadata.

## Interpret the evidence

The adapter samples five recent deployments and up to twenty status events per deployment. It excludes events after the checkout and displays up to three statuses. This bounded sample can miss older deployments. When the latest sampled successful deployment matches the supplied build SHA and another distinct successful revision exists, the agent compares those revisions. Otherwise it inspects the supplied commit. Without a SHA it shows deployment context only.

A file sample includes up to five sanitized paths, addition and deletion counts and a GitHub link. Raw patches, commit messages and tokens stay out of reports. The critic still requires matching Tempo and Loki failures. A deployment or file change alone cannot establish causation. API failures leave telemetry review available. Evidence collection never writes to GitHub. Only the [separate publisher](approvals.md) can create a branch and draft after approval.
