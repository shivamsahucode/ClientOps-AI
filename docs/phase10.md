# Evaluating ClientOps locally

[Demo recording](demo.webm) · [Per-case measurements](evaluation.json) · [Interactive API](http://127.0.0.1:8000/docs)

## How an incident moves through the system

```mermaid
flowchart LR
  User --> UI[Next.js static dashboard]
  UI --> API[FastAPI]
  API --> Keycloak
  API --> OPA
  API --> DB[(Tenant PostgreSQL)]
  API --> Temporal --> Worker
  Worker --> Diagnostics --> Telemetry[Prometheus / Loki / Tempo]
  Worker --> Changes --> GitHub
  Diagnostics --> Critic
  Changes --> Critic
  Critic --> Communication
  Worker --> DB
  API --> Sandbox[Docker sandbox]
  Sandbox --> Review[Verified candidate]
  Review --> Human[Human approval]
  Human --> Publisher --> GitHub
```

Temporal persists workflow progress across worker failures. Separate database identities and OPA checks limit access even when the caller knows another tenant’s case ID. The dashboard uses same-origin sessions. The local language model only participates in the offline experiment.

## Experiment

Run from the project root with the existing Python environment. The first command needs no model. The second requires a locally installed llama3.2:latest in Ollama on loopback port 11434. The CLI never downloads a model. Use a separate output file to retain the recorded comparison.

    python -m clientops.evaluation --output replay.json
    python -m clientops.evaluation --ollama --output comparison.json

The dashboard imports docs/evaluation.json at build time. Replace it only with a three-method run and rebuild. Each strategy receives the same signals. The model receives normalized signals and criteria without the case name or label. The direct rule and workflow critic share decision code. Workflow replay exercises run_steps with in-process handlers. Docker tests separately exercise network transport, policy, telemetry and worker recovery.

| Method | Correct verdicts | Answerable cases solved | Correct abstentions / abstentions | Supported claims |
|---|---:|---:|---:|---:|
| Rules | 38/38 | 18/18 | 20/20 | 18/18 |
| Workflow replay | 38/38 | 18/18 | 20/20 | 18/18 |
| Original Llama 3.2 | 20/38 | 0/18 | 20/38 | No claims |
| Llama 3.2 with normalized inputs | 36/38 | 16/18 | 20/22 | 16/16 |

The preceding prompt scored 22/38 before evidence validation and 36/38 afterward. The new prompt scored 36/38 both before and after validation. The model abstained on both release configuration examples. Its weights are unchanged.

For trace cases, the input adapter maps each distinct fault name to a color in order of appearance. Equal names receive the same color. Llama decides whether both observations are present and match. For other cases the adapter drops context markers and supplies the release and dependency criteria. Both routes offer all four verdicts. This simplifies the classification task. The classifier no longer generates citation indexes. Records store the actual model_prompt and raw_verdict. The validator independently checks support and builds citations. It changed zero verdicts in this run.

There were 12 unique prompts, with 11 correct. The 12 held-out incidents scored 12/12 but all five of their distinct prompts also occur in development after normalization. Treat the split as a consistency check. A separate local robustness check reversed signal order and appended metric to trace cases, excluding previously seen or duplicate prompts. Nine of ten new variants were correct. The reversed release case was missed. The demo recording predates these changes.

The 12 held-out cases cover three fault families reserved from the development split. Their templates overlap the development cases. The test measures four verdict classes, including a broad checkout failure category. It does not establish exact fault identification or production accuracy. The rules encode the synthetic criteria. The model remains offline.

Citation support requires the correct class and exactly the expected evidence IDs without duplicates. Tool selection checks the expected pair of observation and deployment sources, including empty responses. This measures fixed routing coverage. Abstention recall uses all inconclusive cases. Precision uses all abstentions. Empty denominators display a dash.

Replay durations exclude external systems. Model timings include local HTTP and initial loading. The recorded model used 3,532 tokens across 38 requests. External API spend was zero. Local electricity and hardware costs are unmeasured.

## Operational API and threat model

Use the authenticated browser session at 127.0.0.1:8000. The server derives the tenant. GET /dashboard/evaluation takes no parameters and requires admin or auditor access. Missing sessions return 401 and insufficient roles return 403. See [OpenAPI](http://127.0.0.1:8000/openapi.json) for the full route list.

| Returned fields | Interpretation |
|---|---|
| mean_ms | Average database start-to-finish time for completed runs, excluding queue time |
| recovered / interrupted | Reviewed among finished runs with failed or cancelled agent attempts |
| reproduced / candidates | Saved reports with a failing regression before the patch |
| passed / candidates | Saved reports with passing regression and expected output after patching |
| accepted / decisions | Approved among bound decisions, excluding pending reviews and escalations |
| denied, unavailable | Counts of denied policy checks and policy outages |

Saved candidates omit failed generation attempts. Missing regression fields cannot establish success. Acceptance counts decisions and cannot establish reviewer satisfaction. A denial can indicate an expected test. To detect unauthorized grants and tenant leaks, use the access and PostgreSQL negative tests. Each unexpected grant or returned foreign row fails a test. These checks offer no guarantee about untested requests.

| Threat | Control and test |
|---|---|
| Cross-tenant record lookup | Tenant predicates, database isolation and cross-tenant dashboard tests |
| Privilege escalation or policy outage | Server-side OPA checks and fail-closed tests |
| Untrusted patch execution | Restricted sandbox and regression controls, tested in test_remediation |
| Stale approvals or repeated GitHub writes | Bound digest and base revision, publication receipt and retry tests |
| Model data disclosure | Generated signals only, fixed local endpoint, no tool execution from model output |

## Local release and failure demo

Use the README prerequisites for Python, Docker, Keycloak credentials, commerce images, viewer and frontend npm dependencies. Run from Windows PowerShell in the repository root.

    .\scripts\local-release.ps1

This local pipeline starts the commerce stack, checks dependencies and formatting, runs the isolated backend suite and builds and tests the frontend. Run with -Launch on a stopped installation to additionally bring up the main Compose services, migrate the database and start the host worker and API. The build writes frontend/out in place. Use a separate checkout for staging if an active dashboard must remain available. The API and worker stay on the host for loopback authentication, local Git and Docker access. No hosted deployment is required. The existing GitHub workflow is separate and can consume runner minutes.

For the recovery demonstration follow test_crash_replay in tests/test_temporal.py during the full run. It interrupts a worker, resumes the same run ID, and checks successful agent executions and timeline length. The cancellation and retry-limit tests cover termination and bounded retries. The isolated test stack is removed after the run. No production worker needs to be stopped.
