# ClientOps dashboard

The Next.js and TypeScript app exports static files to frontend/out. FastAPI serves these files from the same origin as the API. Fonts and icons are bundled locally. No additional hosting, runtime Node server or browser API key is required. Build output and installed dependencies are ignored by Git.

## Build and run locally

Use Node.js 24 and npm. Run from the directory containing compose.yaml in PowerShell.

    Set-Location frontend
    $env:NEXT_TELEMETRY_DISABLED = "1"
    npm.cmd ci --no-fund --no-audit
    npm.cmd run build
    npm.cmd run typecheck
    npm.cmd test
    Set-Location ..

Follow the [Temporal setup](../README.md#durable-investigations-with-temporal). If upgrading a running installation, restart OPA with `docker compose restart opa` and restart the secured API after the first build. Existing API sessions expire on restart. Without the static build, or in the unsecured demo, the original console handles the root URL.

Use [127.0.0.1:8000](http://127.0.0.1:8000/) for the Keycloak callback and origin checks. The server derives the tenant from the session. The dashboard stores only the auto-refresh preference in local storage. The desktop sidebar becomes a menu on phones.

## Investigation walkthrough

1. Open a recent incident or create one. Choose a release, dependency or limited-evidence simulation for local testing. Live evidence requires the [checkout stack](live.md).
2. An investigator or admin can start a run. The workspace follows the queued job and polls every two seconds while active. Opening a case after a worker restart reads its persisted state. Cancel requests apply to running Temporal jobs.
3. Compare parallel Diagnostics and Changes attempts, the Critic review and Communication report. Inspect the cited evidence and timeline. The report is an unsent draft.
4. For eligible workspace and north checkout failures, use **Generate & verify patch** to run sandbox QA. Inspect the diff and test outcomes. The [review workflow](approvals.md) requires separate review permissions.
5. Open **Approvals** for decisions and **Pull requests** for recorded draft receipts. Publishing and retrying can create a real GitHub branch and trigger CI. Leave these actions unused for a strictly local walkthrough.

## Reading the data

The overview counts all tenant records. The chart groups incident creations by UTC day with their current reviewed status. Investigations count stored runs, which can include retries of failed cases. The investigation list shows the latest state per case. The short INC label uses the first eight characters of the case ID. Links use the full ID.

Agent activity and evidence show recorded attempts and signals. Evaluations compare baseline, hypothesis and review verdicts without measuring accuracy. Administrators can check provider health on [Integrations](integrations.md). Other members see workflow descriptions. Pull requests shows stored receipts without querying GitHub for later PR status changes. Audit logs require an admin or auditor. Refresh review and audit pages manually.

## Verification

The frontend tests run the production export in headless Chrome with intercepted requests. Set CHROME_PATH to a local Chrome or Chromium executable if it is outside the default Windows installation path. Rebuild before testing UI changes. No test publishes a PR. Run the [backend verification](../README.md) separately with the commerce lab running and CLIENTOPS_TEST_COMMERCE set to 1 for full coverage.
