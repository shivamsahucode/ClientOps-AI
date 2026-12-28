# Phase 33 local pilots

Use the disposable HTTPS pilot from [self-hosting](self-hosting.md). The scripts require the loopback profile at https://127.0.0.1:18443, Docker Compose with !override support, the project Python environment, Node with frontend dependencies, Chrome, Git, Express 5.3.0, JDK 21 and offline Maven with Spring Boot 4.2.1 dependencies. Local caches may be in .tools/node17 and .tools/java17. Otherwise use JAVA_HOME, Maven on PATH and the offline Maven repository. Install Express in .tools/node17. Use an activated project environment with FastAPI and Uvicorn. Run commands from the repository root with normal Python assertions enabled.

```bash
python deploy/manage.py health
python deploy/pilots.py
python deploy/checkout_pilot.py
```

Only run the bundled source after review. The three samples execute on the host under the current user with ephemeral loopback ports. They are deliberately faulty lab applications. Do not expose them publicly or substitute third-party code. Prepare the trusted checkout and database images first with `docker compose -f compose.commerce.yaml build gateway commerce-db`. The OTLP collector uses the same Python runtime as checkout. The checkout test creates a unique private Compose project, collects protobuf traces in a temporary filesystem and removes that project's containers and volumes.

## What the tests cover

| Application | Observed failure | Verification |
| --- | --- | --- |
| Express tasks | HTTP 401 for a 60-second fixture session with 30-second expiry | Restore 900 seconds, check access at 60 and expiry at 900 |
| Spring Boot inventory | HTTP 409 after one dispatch deducted two units | Deduct one and confirm successive quantities of nine and eight |
| FastAPI booking | HTTP 504 with a 5 ms deadline for a 40 ms simulated backend | Allow 500 ms, verify success and reject a duplicate with 409 |
| FastAPI checkout | INC-009 caused an actual PostgreSQL pool timeout in the payment service | Verify checkout failure, HTTP 500, timeout, exhaustion and simulated deployment reduction from four connections to one |

The runner creates three local Git repositories from the samples, commits baselines, reads their committed source with the ClientOps static analyzer and checks detected routes against actual requests. It records client-side HTTP observations as OTLP spans with declared expectations and bounded numeric measurements. These are instrumented probes. Only checkout uses native distributed application spans. A replay of the booking response omits the contract and explicit error flag. The dashboard must detect HTTP 504 while withholding attribution.

The browser creates a temporary MFA user, registers applications, rotates scoped telemetry keys, submits spans, revokes keys and checks alert details and rendered diagnoses. Test identities are removed. Organization, application and alert records persist. Screenshots are stored under .tools/pilot-*.png. Observations can be replayed with `python deploy/live_test.py --observations .tools/pilots-RUN/observations.json` using the printed run directory.

## Review and external pilot

The local proposer edits one unique numeric constant matching the observed value in the working copy. Each service is restarted for replay and a boundary check. Review the baseline commit, observations.json, Markdown notes and patch files in the printed .tools/pilots-* directory. A reverse apply check confirms the diff matches the tested working tree. Keep these private. The runner does not publish to GitHub, authorize fixes or use the production sandbox. The example contracts are supplied in advance.

Before an independent pilot, obtain consent for a specific repository, staging environment, telemetry scope, retention period and named reviewer. Use read-only access for indexing and a separate disposable sandbox for untrusted changes. Ask the team to withhold the cause of a test fault. Record detection, diagnosis, false positives, reviewer feedback and regression results. Require a human to approve the exact diff and base revision before creating a draft PR through the authorized GitHub workflow. Revoke credentials and remove test data according to the agreed retention policy. No external team or repository was involved in the local run.
