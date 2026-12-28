# Investigate a checkout trace

Use the [setup guide](../README.md#phase-5-live-mcp-investigations) to start the commerce stack, provision the reader and run ClientOps. Use local lab data only.

For a self-service organization, use [Live workspace checkout](workspaces.md#live-workspace-checkout). The following steps apply to the seeded north account.

1. In [Checkout lab](http://127.0.0.1:19000/) submit an order using the north key, v18 and INC-001. Copy its trace ID. Allow time for the telemetry exporters to flush.
2. Sign in as north-investigator at [ClientOps](http://127.0.0.1:8000/). Choose **Live checkout trace**, enter the ID and describe what you saw. For API clients use POST /incidents with a ticket and a scenario of the form **live:&lt;32 lowercase hex characters&gt;**. Send POST /incidents/{id}/investigate and poll GET /incidents/{id} when queued.
3. Look for a matching missing region error from Tempo and Loki. Repeat with INC-002 for a shipping timeout or INC-008 for incomplete evidence. A healthy checkout also lacks a confirmed failure. Create a fresh investigation if the first ran before ingestion.

## Evidence boundaries

The incident stores the trace selection independently of ticket text. OPA matches the stored scope and role. The signed agent request binds that selection to the tenant, case and run. Each specialist launches one fixed-scope stdio MCP server with a single argument-free read_case_evidence tool.

- Diagnostics validates the server spans returned by Tempo against the tenant and trace. The gateway span supplies the release and HTTP status for a tenant-specific Prometheus query. This is the current cumulative request count and can reset when the gateway restarts. It cannot establish the incident's blast radius.
- Changes reads checkout events from the last hour in Loki. It filters by tenant and trace, checks the JSON fields again and returns selected runtime configuration and recognized errors. A build fingerprint describes the running code. For north and configured organizations, [GitHub evidence](github.md) adds deployment status and file changes when configured. The source fingerprint and Git SHA are separate values.
- The deterministic reviewer requires a failed checkout span and matching log for the selected trace. It reports one request's observed failure, suggests a follow-up and drafts an update. Missing signals leave the cause open. Backend errors fail collection and allow Temporal retries. Live cases never substitute sample evidence.

The shared Grafana Viewer can query all lab tenants. Isolation occurs in ClientOps and the adapters. Keep the reader credential private and use separate telemetry identities or an enforcing proxy for production isolation. Only the provisioning command needs Grafana admin access. Run python -m clientops.dbconfig to generate CLIENTOPS_VIEWER_PASSWORD in the ignored .env file. CLIENTOPS_VIEWER_PASSWORD_FILE overrides it for a mounted secret. A recreated telemetry container can lose both its history and its viewer.

## Verification

With the checkout stack and reader ready, run the following in PowerShell. This adds synthetic orders and creates a disposable ClientOps test stack.

    $env:CLIENTOPS_TEST_COMMERCE = "1"
    .\.venv\Scripts\python.exe scripts\verify_compose.py
