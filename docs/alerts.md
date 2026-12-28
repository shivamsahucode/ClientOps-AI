# Automatic incidents and alert triage

Start ClientOps with `.\clientops.cmd`. Select your organization and register an application in **Applications**. Open **Alert sources** for the intended environment. Submit a support report to try the workflow without any integrations.

Open **Alert inbox**, select the incident, and inspect its timeline and related telemetry when available. Admins and investigators can assign a team label, acknowledge, and resolve. Assignment does not send notifications. Response targets start at first receipt and stop at acknowledgement or resolution.

| Severity | Priority | Target |
| --- | --- | --- |
| critical | P1 | 15 minutes |
| high | P2 | 1 hour |
| medium | P3 | 4 hours |
| low | P4 | 24 hours |

## Telemetry

[Connect an OTLP exporter](telemetry.md). Failed spans and error logs automatically create incidents. Production defaults to high and other environments to medium. Fatal logs are critical. Repeated observations for the same application, environment, service, failure category and severity group into an open incident within 15 minutes of the last observation. Counts include exporter retries. Logs and spans for one request can produce distinct alerts. Metrics alone do not trigger alerts. These incidents require triage and do not run the checkout simulator or generate patches.

## Phase 19 application investigation

Open an alert to see the investigation. ClientOps recalculates it from retained telemetry on each detail request. It uses only the alert's organization, application and environment. No model, GitHub request or paid API is involved.

- For a linked trace, follow parent IDs through successful and failed spans. If every failing branch ends at the same failing service, inspect that service first. HTTP 5xx codes, exception counts and services with error logs provide evidence. Logs alone cannot identify a failing branch.
- For an alert without a trace ID, show activity on the named service from 10 minutes before to 2 minutes after its last receipt. Timing alone cannot establish a cause.
- Matching trace and span IDs count once. Conflicting duplicates, cycles, multiple failing leaf services or a result exceeding 500 observations suppress the recommendation. Missing spans and retention limits can hide downstream failures. Treat the recommendation as a starting point.
- The report lists configured dependencies and repository names for the suggested service, falling back to the alert service. It does not inspect repository contents or change code. The report can change as spans arrive or expire and is not a permanent evidence archive.

Try the [FastAPI demo](telemetry.md) and open its HTTP 503 alert. Compare the failed span count with the observation count and expand **Related telemetry** to review the samples.

## Phase 21 local AI investigation

Admins and investigators can [run investigation agents](alert-agents.md) on open alerts to compare failure counts, retrieve runbooks and review a suggested next check.

## Incoming webhooks

As admin, select the channel, copy its URL and choose **Create or rotate secret**. Store the displayed secret in the sender's secret store. Rotation invalidates the previous secret. Revoke unused channels. Use HTTPS beyond loopback. GitHub cannot deliver directly to localhost. The local setup requires no public tunnel or paid provider.

For REST / JSON, set ALERT_URL and ALERT_SECRET in your local environment and send this PowerShell request.

```powershell
$headers = @{ Authorization = "Bearer $env:ALERT_SECRET" }
$body = @{ event_id = "ticket-101"; title = "Checkout failed"; service = "checkout"; severity = "high" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri $env:ALERT_URL -Headers $headers -ContentType application/json -Body $body
```

Retry with the same event_id to avoid creating a duplicate. Use a new ID for a new incident. Each channel accepts POST bodies up to 256 KiB.

- **Alertmanager** uses bearer authentication. Send up to 50 alerts with status firing or resolved, startsAt, labels.alertname and optional labels.service and labels.severity. The fingerprint (or labels) and start time identify the occurrence. Enable resolved deliveries to close incidents.
- **GitHub Issues** uses the channel secret for X-Hub-Signature-256 over the raw JSON body. Subscribe to issues events. Opened and closed actions use repository name and issue number. Reopening is unsupported.
- **Email** requires a trusted relay that POSTs a raw RFC 822 message with bearer authentication. ClientOps uses Subject and deduplicates by Message-ID or a digest of the message. It does not poll a mailbox or retain the body and attachments.

Keep secrets and personal information out of subjects, titles, service names and labels. Use only trusted sources.

## Investigating a customer report

Enter the optional 32-character lowercase hexadecimal request trace ID in the support form or send trace_id on a support or webhook ticket. A matching trace connects the report to the failing spans in the same application and environment. Earlier incidents match by affected or suspected service over 30 days. The panel shows up to eight related records. Impact counts unique retained traces for the target service by arrival time, from ten minutes before to two minutes after the last alert. This measures sampled traffic, not customer counts.

For GitHub change correlation, register the service repository as owner/name, configure the existing signed GitHub channel and subscribe to deployment_status events. Successful events must match the channel environment and registered repository. ClientOps retains the commit SHA, repository and deployment time as a structured log. Set the OTLP resource attribute vcs.ref.head.revision to the running 40-character lowercase Git commit SHA. The latest successful deployment per repository within one hour before failure is compared with failed spans. A match suggests investigating a regression. A mismatch raises a warning. This does not inspect a diff or prove causality.

The timeline uses UTC event times and shows up to 40 entries. Send timestamped logs with trace IDs and target-service OTLP numeric measurements. The latest values in the preceding five minutes are considered for system.cpu.utilization and system.memory.utilization (fractions), db.client.connection.pending_requests, db.client.connection.wait_time, db.client.connection.timeouts and db.client.operation.duration. Utilization at or above 90% and positive pending requests prompt further checks. Histogram-only data needs a numeric export for this panel. The panel runs locally without invoking a model.
