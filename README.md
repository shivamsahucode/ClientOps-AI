# ClientOps · Incident investigation and human-reviewed remediation

ClientOps helps an engineer trace a customer incident to a likely cause, test a proposed code change in isolation and decide whether to open a pull request.

[Try the interactive demo](https://shivamsahucode.github.io/clientops-demo/) · [Reproduce a real bug](https://shivamsahucode.github.io/clientops-demo/#repair) · [Release audit](docs/release-readiness.md)

## Run ClientOps on your laptop

Install Docker with Compose v2 or newer and use Linux containers. Use a current BuildKit version that supports Dockerfile COPY exclusions. Check that Docker points to **your local engine** with ``docker context ls``. Clear any remote Docker or Compose overrides first. Download and extract this repository or clone it with Git. From the repository root, run one command.

```sh
docker compose -f laptop.yaml up --build -d --wait --wait-timeout 420
```

Open [the local dashboard](https://127.0.0.1:28443/). The installer generates a self-signed certificate. Expect a browser warning on this exact loopback address. Do not install the certificate as a system trust root. Retrieve your temporary password in a private interactive terminal after startup.

```sh
docker compose -f laptop.yaml run --rm --no-deps setup password
```

1. Sign in as **pilot-owner**, change the initial password and enroll a TOTP authenticator. The command above only displays the original password.
2. Choose **New organization** and create a workspace. Register an application such as Storefront and a staging service such as payments-api.
3. Choose **Create sample incident**, open the case and select **Start investigation**. The sample uses simulated evidence. The API, access checks, PostgreSQL, Temporal worker and dashboard run locally.

Stop the stack while keeping accounts, data and local keys with ``docker compose -f laptop.yaml down``. Restart with the same startup command. To troubleshoot, run ``docker compose -f laptop.yaml ps -a``. Successful setup and migration containers exit with code 0. Use a separate Docker project name and stop the other installation first if you need independent volumes on the same machine. Never use ``down -v`` on data you want to keep.

**Scope and cost.** This is a local evaluation build. You need internet access for initial package and image downloads, a free port 28443, and enough local capacity for nine running containers. Start with 4 CPUs, 8 GB available to Docker and 15 GB free disk as planning estimates. Tested with Docker Desktop on Windows using Linux containers. Native Linux, macOS and ARM hardware remain unverified. No host Python, Node, paid API, maintainer account or remote Docker service is required. The machine running Docker supplies compute and storage. Local Docker administrators can read the volumes.

The default run excludes the separate checkout lab, Grafana, model downloads, GitHub writes and code execution sandboxes. It never mounts the Docker socket. See the development instructions below for those workflows. Optional Ollama uses the ``ai`` profile and requires a separately installed model. Keep the stack on loopback and use synthetic data. [Known deployment findings](docs/release-readiness.md#deployment-image-review) include Temporal dependencies. This release is for local evaluation only.

## Review the project in two minutes

1. Open **Repair lab** and enter `-1500` ms. JavaScript rounds the number to −1, but ms 2.1.3 used the unrounded magnitude to choose the plural. Click **Run 88 checks** to compare the original (84 passed) and candidate (88 passed).
2. Open **Other release results** to see why the bytes repair went to a human. Across five pinned releases, two defects reproduced and one candidate passed verification. Neither was merged upstream.
3. Switch to **Investigation** and follow a simulated checkout timeout through the QA and approval steps.

[![Browser comparison showing the original “-1 seconds” and patched “-1 second” with check results](docs/repair-preview.png)](https://shivamsahucode.github.io/clientops-demo/#repair)

The browser runs the adapted formatting checks. The model and Docker results come from a [recorded local experiment](docs/repair-lab.md). Inspect the [Python implementation](clientops/lab_repair.py), [tests](tests/test_repair_lab.py) and [browser replay](portfolio/repair.js).

## How a repair moves through ClientOps

```mermaid
flowchart LR
    UI[Next.js dashboard] --> API[FastAPI]
    API --> DB[(PostgreSQL)]
    API --> W[Temporal worker]
    W --> M[Local Ollama proposal]
    M --> T[Docker verification]
    T -->|Checks fail| E[Escalation]
    T -->|Checks pass| H[Human review]
    H -->|Approved and configured| G[GitHub draft PR]
```

The diagram shows the broader workflow. The experimental release lab stops at human review.

## Preview from a clone

Run `python scripts/preview_portfolio.py` with Python 3.12 or later, then open the printed loopback URL. On Windows, `py scripts/preview_portfolio.py` also works. This static preview uses a system font and requires no installation, account or API key. Press Ctrl+C to stop it.

[Architecture](docs/architecture.md) · [Portfolio walkthrough and tests](docs/portfolio.md) · [Security reporting](SECURITY.md) · [Contributing](CONTRIBUTING.md)

[Launch and evaluation guide](docs/launch.md) · [Roadmap and delivery status](ROADMAP.md) · [Self-hosting and disaster recovery](docs/self-hosting.md) · [Local pilot tests](docs/pilot-testing.md)

[Repository indexing and code search](docs/repositories.md)

[Disposable repository sandboxes](docs/sandbox.md)

[Local AI fix generation and independent review](docs/dynamic-fixes.md)

[Automated QA and before-and-after reports](docs/quality.md)

[Automatic incidents, incoming webhooks and alert triage](docs/alerts.md)

[Workspace knowledge base and local RAG](docs/knowledge.md)

[Investigate application alerts with local AI](docs/alert-agents.md)

## Everyday startup in VS Code on Windows

**Existing installations** — read the [database migration note](docs/release-readiness.md#existing-postgresql-volumes) before starting the updated stack. The new image refuses unmarked database volumes.

**Local evaluation only.** The [image review](docs/release-readiness.md#deployment-image-review) has open security findings. Use the static preview for portfolio review. Keep the development services on loopback and use synthetic data.

Open the folder containing compose.yaml in VS Code. On Windows use Python 3.12 with the py launcher, Docker Desktop with Linux containers, Git and Node.js 24 with npm. Choose **Terminal → Run Task → ClientOps: Start** or run this in the terminal.

    .\clientops.cmd

Open [ClientOps](http://127.0.0.1:8000/). The script creates or reuses .venv, installs dependencies when needed, generates missing local credentials, starts both Compose stacks, applies migrations, configures Keycloak and Grafana, and builds the dashboard. The API and worker run in the background. See .tools/start-*.err for diagnostics. Offline Ollama benchmarking is separate.

The same command prepares the Express task sample and builds the Spring Boot inventory sample with Maven when its dependencies change. It reuses local caches under .tools. The booking sample uses the project Python environment. On a new PC, install JDK 21 and Maven 3.9 for the optional inventory sample. Open [the product guide](http://127.0.0.1:8000/launch). Startup does not submit test incidents.

For the separate self-hosted HTTPS environment choose **ClientOps: Start HTTPS pilot** or run `.\clientops.cmd -Pilot` instead. First setup prompts for the origin and owner email and needs OpenSSL. Use `.\clientops.cmd -Pilot -Stop` to stop just that stack. The pilot uses its own data and credentials. For release upgrades use [the deployment guide](docs/self-hosting.md).

See [.env.example](.env.example) for port defaults, automatically generated credentials and optional GitHub settings. Keep the actual .env private and retain it with your local database volumes. First setup needs internet access for packages and container images. Use **ClientOps: Stop** to shut down from VS Code.

To stop the managed processes and both Compose stacks while keeping volumes, finish active investigations first and run

    .\clientops.cmd -Stop

Use -Rebuild to force a frontend build after deleting source files. Stop and restart after backend code changes. Existing manually launched services are reused and must be stopped separately.

[Watch the local demo](docs/demo.webm) · [Architecture, evaluation and threat model](docs/phase10.md) · [Dashboard setup](docs/dashboard.md)

Follow a checkout failure from a customer ticket through parallel telemetry and change checks, a cited diagnosis, sandbox verification and a human decision. Temporal handles retries and worker recovery. Keycloak, OPA and PostgreSQL enforce access boundaries.

On 38 synthetic incidents, the rules and workflow replay scored 38/38. Local Llama 3.2 scored 36/38 before validation with normalized inputs, up from 22/38 with the earlier prompt. These cases yield 12 distinct prompts. Both misses were release configuration incidents. The demo video shows the original benchmark. Open **Evaluations** to inspect the held-out split and compare the methods. Administrators and auditors can also inspect tenant operations.

ClientOps is a starter for an AI forward-deployed engineering portfolio project. It turns one customer ticket into a traceable engineering handoff. The local demo uses deterministic reviews, live checkout telemetry and GitHub evidence. An authorized workspace or north approver can authorize a draft GitHub pull request with a separate publisher credential. ClientOps never merges or deploys changes.

## Phase 17 application telemetry

After restarting the local launcher, go to **Applications**, select an application and environment and open **Application telemetry**. Admins can issue an ingestion key for OpenTelemetry HTTP exporters. See [exporter setup and sample applications](docs/telemetry.md) for FastAPI, Express and Spring Boot.

## Phase 16 applications and services

Open **Applications** to register applications, group services by environment, link repositories, map dependencies and check Prometheus scrape health. Restart the local launcher after active investigations finish to apply migration 010 and load the new policy. See [application setup and monitoring labels](docs/applications.md).

## Phase 15 self-service integrations

After investigations finish, restart with `.\clientops.cmd -Stop` and `.\clientops.cmd`. This generates a local encryption key and applies migration 009. In **Integrations**, workspace and north administrators can save, test, rotate or disconnect GitHub, Prometheus, Loki and Tempo settings. Local telemetry works without external accounts. [Connection setup and limitations](docs/integrations.md).

## Phase 14 workspace remediation and draft PRs

Restart the launcher after active investigations finish to apply migration 008 and reload the API, worker, dashboard and OPA. Assign a separate **Approver** in Settings. For a GitHub-linked workspace checkout with a duplicate charge or invalid quote, use **Generate & verify patch** and inspect the QA report. [Configure workspace reviews](docs/workspaces.md#workspace-remediation) before enabling any GitHub writes. The local tests simulate publication.

## Phase 13 live workspace integrations

Restart with `.\clientops.cmd -Stop` and `.\clientops.cmd` after active investigations finish. Startup generates a local workspace signing key and updates the commerce database without clearing orders. Existing and new self-service organizations can use **New incident → Live workspace checkout**. Choose a fault, create the incident, wait about 10 seconds and start the investigation. See [live workspace setup](docs/workspaces.md#live-workspace-checkout) for optional read-only GitHub history.

## Phase 12 organizations and workspaces

Start with `.\\clientops.cmd` from a stopped installation. If upgrading, stop the managed services first with `.\\clientops.cmd -Stop`, then start them. The launcher generates the new local database credential, applies migration 007 and rebuilds the dashboard. See [workspace setup and permissions](docs/workspaces.md).

On [ClientOps](http://127.0.0.1:8000/), verify a new account and choose **New organization** to create a workspace or **Join team** to use an existing invitation. The two choices are exclusive for each account.

## Phase 11 account setup

Use [ClientOps](http://127.0.0.1:8000/) in a private browser window for a new account. Open [Mailpit](http://127.0.0.1:18025/) in another tab in the same window. This development mailbox captures all outbound messages. Use synthetic addresses such as teammate@example.test. No messages go to external providers.

1. Choose **Create an account**, complete the Keycloak form and open the **Verify email** message. Follow its link in the same browser profile. If the sign-in session expires, sign in again.
2. In a separate browser profile, sign in as north-admin and open **Settings → Invite a teammate**. Enter the same email address and select **Send invitation**. Invitations can also be sent before signup.
3. In Mailpit, copy the single-use code from the team invitation. Return to **Join your team** and paste it within 24 hours. The new user receives support access to the inviting workspace. A verified account without an invitation cannot access the dashboard.
4. To reset a password, use **Forgot password?**, enter the username or email, and follow the **Reset password** link in Mailpit. Use a test account to avoid changing the credentials of the seeded demo users.

The local mailbox is shared across tenants and includes sensitive verification and password reset links. Anyone with access to it can reset demo accounts. Run only on a trusted single-user machine. Never expose the inbox or port-forward it. This setup is unsuitable for real customer email.

The launcher applies migration 006 and runs `python -m clientops.setup_accounts` for existing Keycloak realms. When upgrading manually, update the Compose stack, restart OPA, run those steps, rebuild the dashboard and restart the API. Mailpit uses loopback ports 18025 (UI) and 11025 (SMTP). Invitation acceptance is recorded in team_invites. Migration 007 links each accepted invitation to a workspace_members record using the Keycloak subject. Existing provisioned accounts still require their original realm roles and database memberships.

## Phase 9 dashboard

Build the [Next.js dashboard](docs/dashboard.md) before launching the secured API. Open [ClientOps](http://127.0.0.1:8000/) and sign in through Keycloak. **New incident** opens a ticket. Select **Start investigation** on its workspace to run the agents. **Approvals** opens the patch review queue. The [classic console](http://127.0.0.1:8000/classic) remains available.

## Phase 4 checkout lab

The separate [commerce application](docs/commerce.md) generates real HTTP traffic and synthetic payment records. Run it alongside ClientOps using the project's Python environment and Docker Desktop.

    .\.venv\Scripts\python.exe -m clientops.dbconfig
    docker compose -f compose.commerce.yaml build gateway
    docker compose -f compose.commerce.yaml up -d --wait

Open [Checkout lab](http://127.0.0.1:19000/) and use COMMERCE_NORTH_KEY from the ignored .env file. Start with a healthy order and compare INC-001 across v17 and v18. See the [checkout dashboard](http://127.0.0.1:13000/d/commerce-lab) for latency, errors and logs. Follow the live setup below to investigate a trace.

## Phase 5 live MCP investigations

After the checkout stack is healthy, provision the Grafana Viewer from the project directory. Repeat after recreating the disposable telemetry container.

    .\.venv\Scripts\python.exe -m clientops.setup_viewer

Start the worker and API as described below. Generate an INC-001 checkout on v18, copy the trace ID and allow a few seconds for export. In the [investigation console](http://127.0.0.1:8000/) sign in for the same tenant, select **Live checkout trace**, paste the ID and start the investigation. See [live evidence and verification](docs/live.md).

## Phase 6 GitHub evidence

The north Changes agent can correlate [GitHub deployments and code changes](docs/github.md) with a live checkout. Configure the repository, environment and read-only credential in local settings. Verify access with `python scripts/check_github.py`.

## Phase 7 sandbox verification

After a live north investigation of INC-005 or INC-006, select **Generate and verify patch**. ClientOps uses the GitHub commit linked to the trace and tests the proposed change in temporary Docker containers. Successful reports await human review in PostgreSQL. See [sandbox setup, supported failures and limits](docs/remediation.md).

## Phase 8 human review and draft pull requests

Open **Approvals** in the dashboard or **Patch review queue** in the classic console. Sign in as north-reviewer to inspect and escalate or north-approver to decide. Decisions bind the target repository, patch ID, base commit, digest and draft-only action. See [approval setup and recovery](docs/approvals.md) before enabling publication. Track existing drafts and verify deployed fixes with the [PR lifecycle guide](docs/pr-lifecycle.md). Open the dashboard bell for [notifications, customer drafts and local email testing](docs/notifications.md).

Use [incident feedback and local evaluation](docs/learning.md) to review diagnoses, reuse retested solutions and compare installed models against workspace labels. See the [security and recovery operator guide](docs/hardening.md) for MFA, session controls, monitoring and offline maintenance.

Administrators and auditors can open [Analytics](http://127.0.0.1:8000/#analytics) for incident and service trends, team performance, cost scenarios and exports. See [report definitions and testing](docs/analytics.md).

## Durable investigations with Temporal

Run from the directory containing compose.yaml with Docker Desktop running. After creating the Python 3.12 environment, use PowerShell to install dependencies, add any missing local credentials, start the six services and launch a worker.

    .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
    .\.venv\Scripts\python.exe -m clientops.dbconfig
    docker compose up -d --wait
    .\.venv\Scripts\alembic.exe upgrade head
    .\.venv\Scripts\python.exe -m clientops.worker

In a second terminal in the same directory, start the API.

    .\.venv\Scripts\python.exe -m clientops.runtime --temporal

Open http://127.0.0.1:8000/ and choose **Sign in with Keycloak**. Use the exact address because the OIDC callback is registered for this host and port. Sign in as `north-investigator` using the generated `KC_NORTH_INVESTIGATOR` value in your private .env. Sessions last up to ten minutes. Ending the local session does not end Keycloak SSO. Use separate browser profiles to compare roles.

The worker owns the four agents. The API can accept jobs while the worker is stopped. The default application database port is 15432 and the Temporal port is 7233. Override CLIENTOPS_DB_PORT and TEMPORAL_PORT in .env if needed. Temporal and Keycloak each have a private PostgreSQL service and persistent volume. See [security setup](docs/security.md) for accounts, permissions, credential handling and limitations.

The investigation POST returns HTTP 202 with a run ID and a Location header. Poll that incident until its run ID matches and status reaches reviewed or failed. A queued case keeps its previous database state until the worker starts. Repeating the POST joins an active execution. Reviewed incidents return HTTP 200. Use POST /incidents/{case_id}/cancel for a running job. A cancelled investigation records investigation_cancelled and uses the retryable failed state. Reopen a case with GET after an API restart using a fresh token. The console stops polling after three minutes without cancelling work.

Stop the API and worker with Ctrl+C and use `docker compose down` to preserve the three volumes. The development project retains its clientops-phase2 name. The native PostgreSQL cluster is separate.

## PostgreSQL mode

To verify Docker Desktop after Windows restarts, open Docker Desktop, wait for the engine, then run the following command from this directory with the existing .env and .venv.

    .\.venv\Scripts\python.exe scripts\verify_compose.py

This runs the isolated Compose project `clientops-phase3-test` on Docker-assigned loopback ports, checks SQL connectivity, applies migrations and runs the entire test suite including real Keycloak sign-in, OPA decisions, worker termination and recovery. It stops the test services afterward and retains their volumes.

The original SQLite demo remains the default and accepts only its own temporary tokens. Use `--postgres` for inline execution with Keycloak and OPA. Both modes support `GET /incidents?limit=25&offset=0`. Existing SQLite files are independent of the new database.

After installing the Python dependencies below, run these commands from the source directory with Docker Compose available. Generate credentials only on first setup. Keep the ignored .env with its matching volume.

    .\.venv\Scripts\python.exe -m clientops.dbconfig
    docker compose up -d --wait db keycloak opa
    .\.venv\Scripts\alembic.exe upgrade head
    .\.venv\Scripts\python.exe -m clientops.runtime --postgres

Use `docker compose down` to stop the database while preserving its volume. The migration creates cluster-wide clientops_north and clientops_south roles and requires a dedicated development cluster. Run migrations as the owner. Never use owner credentials for API queries.

To exercise both backends against a migrated demo database, run the following in PowerShell. The tests insert synthetic cases that remain in the history.

    $env:CLIENTOPS_TEST_POSTGRES = '1'
    .\.venv\Scripts\python.exe -m unittest discover -s tests -v

The optional native Windows cluster uses port 55432. Set CLIENTOPS_DB_PORT accordingly only if the host allows that port. Windows may reserve it for virtualization.

    .\.tools\package\native\bin\pg_ctl.exe -D .tools/pgdata -l "$PWD\.tools\postgres.log" -o "-h 127.0.0.1 -p 55432" -w start
    .\.tools\package\native\bin\pg_ctl.exe -D .tools/pgdata -w stop

## Run on Windows (PowerShell)

Open PowerShell in the directory containing requirements.txt. If .venv already exists, skip setup and use the launch command below. For a fresh checkout with Python 3.12 installed, run

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

Run the development checks and launch the server

    .\.venv\Scripts\python.exe -m pip check
    .\.venv\Scripts\ruff.exe check clientops tests
    .\.venv\Scripts\ruff.exe format --check clientops tests
    .\.venv\Scripts\python.exe -m unittest discover -s tests -v
    .\.venv\Scripts\python.exe -m clientops.runtime

Run in a normal PowerShell session that permits temporary SQLite files and subprocess pipes. The tests use local ports 18110–18113. If the virtual environment uses a project-local Python under .tools, keep that directory alongside .venv.

## Run on Linux or macOS

    python3.12 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python -m clientops.runtime

Dependencies are downloaded during installation. Investigation itself uses local processes only. The demo has been verified on Windows and Linux with Python 3.12.

Open **http://127.0.0.1:8000/**. Paste the temporary north token from the server terminal, choose a fixture and start the investigation. The evidence, draft customer update, decision comparison, and timeline come from the API. Swagger API docs are at **http://127.0.0.1:8000/docs**. Stop the demo with Ctrl+C. The default SQLite file stores cases between launches; the temporary tokens do not carry over. Do not put real customer data in this demo.

The API binds to 127.0.0.1:8000, and the four agent services bind to consecutive loopback ports starting at 8110. If those ports are busy, pass e.g. --port 8010 --agent-port 8210. Set --db to use a different database path.

## What to demo

All three tickets say “Checkout errors began after the deploy.” Change only the available evidence:

| Fixture | Distinguishing evidence | Expected decision |
|---|---|---|
| New version fails | Old version is healthy; failing trace and rollout record agree on a missing setting | Investigate release configuration |
| Both versions fail | Same shipping quote timeout on old and new versions | Investigate a shared dependency |
| Incomplete telemetry | Aggregate count and a rollout marker, no breakdown or trace | Abstain; ask for per-version rates and a failing trace |

The communication specialist drafts a customer update but never sends it. “Reviewed” is not “resolved.”

## Tests and benchmark

Run from the source root using the venv’s Python:

    python -m unittest discover -s tests -v

For SQLite, use the printed demo token. For secured modes the benchmark needs a valid Keycloak investigator access token with audience clientops-api. Keep credentials out of shell history and logs.

    # PowerShell
    $env:CLIENTOPS_DEMO_TOKEN = "paste-token-from-running-demo"
    .\.venv\Scripts\python.exe -m clientops.benchmark

    # macOS or Linux
    export CLIENTOPS_DEMO_TOKEN="paste-token-from-running-demo"
    .venv/bin/python -m clientops.benchmark

The committed [benchmark output](docs/benchmark-results.json) is from a run of the documented local server. The reviewer and direct baseline use the same deterministic evidence rules and see the same evidence; a tie is expected. The separate critic stage demonstrates the ability to revise a provisional hypothesis, not an accuracy win. The fully distributed path costs extra time. Workflow time includes collection and draft generation, critic RPC time includes transport, and baseline time is compute-only; these are different boundaries, not a fair speed comparison. Three fixtures are an acceptance gate, not a statistical benchmark of an AI model.

See [architecture and boundaries](docs/architecture.md) for what this version implements and what remains.

## License

Original ClientOps code is available under the [MIT License](LICENSE). Third-party components retain their own licenses, including the [ms formatter](portfolio/ms-LICENSE.txt) and the Inter font distributed with the public demo.
