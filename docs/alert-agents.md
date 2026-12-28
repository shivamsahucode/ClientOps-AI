# Phase 21 · Investigating an application alert

Run `.\clientops.cmd` to apply migration 014 and start the API, Temporal and worker. Use a local Ollama instance with llama3.2:latest for suggestions. No cloud fallback, model downloads or GitHub credentials are required.

1. Send [OTLP traces](telemetry.md) from the application. Include parent and child span IDs and error status. For a quick test use the FastAPI example.
2. Optionally add a reviewed [runbook](knowledge.md) with the service name and error code in its title.
3. As an admin or investigator, open **Alert inbox**, select an open alert and click **Run AI investigation**. You can leave the page while it runs.
4. Compare the saved findings with **Related telemetry**. Check the cited runbook version and the scope of the samples before acting. A person still decides whether to acknowledge, resolve or investigate further.

## What runs

One Temporal workflow schedules a bounded analysis activity. The worker rechecks the requesting user's authorization before reading evidence and before saving findings. It loads the workspace, application and environment from the stored alert. The browser cannot supply a repository, query, model endpoint or service override.

- Trace analysis follows the linked spans and identifies a service to inspect. Conflicts, truncated traces, missing trace IDs or multiple failing leaf services suppress model suggestions.
- Baseline analysis counts unique trace and span pairs for the target service in two consecutive ten-minute windows ending at the last alert receipt. These are counts from retained telemetry, not request-level error rates. Missing samples do not establish a healthy baseline.
- The worker retrieves up to two workspace knowledge passages using the target service and alert title. Separate local model calls assess the trace and look for a diagnostic check in the passages. Citations are validated separately and renumbered for the combined report. It has no tools or write access.
- The reviewer checks the citation numbers and requires the trace source. If the model is busy, offline or fails citation checks, the report shows evidence only. Citation checks cannot establish that a suggestion is correct or safe. Treat generated text as untrusted.

## Recovery and retention

The authenticated POST endpoint is `/incidents/{case_id}/agents`. Poll `GET /incidents/{case_id}/alert` for `ai_job`. Only one current run per alert is accepted. Temporal allows two analysis attempts with a 210-second timeout each. A running job expires after eight minutes. If dispatch fails or the worker stays offline, restart the local stack and retry. New grouped observations mark the report stale. Late completions cannot replace a newer run or write to a resolved alert.

The latest run replaces the previous report on the alert. The incident timeline retains run IDs and outcomes. Workspace readers can see saved suggestions and references even if a runbook is later changed or removed. Keep secrets and personal data out of documents and telemetry. This workflow does not run the checkout simulator, execute patches, publish PRs or change alert status.
