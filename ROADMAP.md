# ClientOps roadmap

Build a self-hosted incident investigation and human-reviewed remediation platform. Target ₹0 additional software and service expenditure using existing hardware, local models, local testing and customer-provided infrastructure. Check licensing and operating costs before pilots. Keep evidence tenant-scoped and require human approval for changes.

## Delivery record

Historical entries reflect repository history and documentation. They have not all been retested. The supplied plan begins with detailed requirements at Phase 16. Phases 1–3 are grouped because the initial release combines them.

| Phase | Acceptance criteria | Status and remaining work |
|---|---|---|
| 1–3 | Persist investigations, orchestrate durable runs and isolate tenant access | Initial release. Confirm original phase boundaries |
| 4 | Generate synthetic orders and inject isolated faults | Checkout lab implemented |
| 5 | Retrieve trace-scoped monitoring evidence via MCP | Implemented |
| 6 | Retrieve read-only GitHub evidence | Implemented for supported flows |
| 7 | Reproduce checkout failures and verify candidate patches | Implemented for selected faults |
| 8 | Bind draft PR publication to human approval | Implemented |
| 9 | Inspect tenant-specific investigations on the dashboard | Implemented |
| 10 | Evaluate diagnoses and run local release checks | Implemented |
| 11 | Sign in, recover accounts and invite teammates | Implemented |
| 12 | Manage organizations and roles | Implemented |
| 13 | Run a workspace checkout and inspect authorized evidence | Implemented |
| 14 | Verify workspace patches and review draft PRs | Prototype milestone reached |
| 15 | Manage integrations from the workspace | Implemented. Audit provider coverage |
| 16 | Register applications, services and dependencies | Catalog implemented. Audit health reporting |
| 17 | Collect scoped logs, metrics and traces | Ingestion and examples implemented |
| 18 | Open, group and triage incidents automatically | Implemented. Audit all intake channels |
| 19 | Index authorized repositories and search code | Passed local acceptance. [Repository indexing and search](docs/repositories.md) available in Applications |
| 20 | Retrieve organization-specific evidence with citations | Partial. Local document retrieval exists. Verify automatic source and fix ingestion |
| 21 | Investigate unseen incidents with local models | Partial. Cited agent workflow exists. Validate planning, confidence and escalation |
| 22 | Explain failures with evidence and conflicting hypotheses | Passed local acceptance on checkout and reporting fixtures. External pilot pending |
| 23 | Dynamic sandbox environments | Passed local acceptance for three [offline test profiles](docs/sandbox.md). External pilot and isolation review pending |
| 24 | AI-powered dynamic code fixing | Passed local acceptance for [single-expression Python fixes](docs/dynamic-fixes.md). Other languages and multi-file fixes remain out of scope |
| 25 | Advanced automated QA | Passed local acceptance for Python candidates and checkout recipes. [Verification rules and live test](docs/quality.md) |
| 26 | GitHub PR lifecycle management | Implemented locally. Live draft verified, CI permissions and real post-deployment acceptance pending |
| 27 | Communication and notifications | Implemented and tested locally with Chrome, PostgreSQL and Mailpit. Company channels opt in |
| 28 | Continuous learning and feedback | Implemented locally. Feedback, retrieval, scoped memory and two-model comparison verified |
| 29 | Enterprise security hardening | Local controls and recovery drill verified. Pilot approval pending independent security review |
| 30 | Enterprise analytics and reporting | Implemented locally. Management dashboard, CSV and PDF exports verified |
| 31 | Self-hosted production deployment | Local HTTPS pilot verified. Linux site acceptance pending |
| 32 | Performance, reliability and scalability | Pilot baseline verified. Extended soak and capacity ceiling pending |
| 33 | Real-world pilot testing | Four local applications verified. Consenting team and approved draft PR pending |
| 34 | Product launch preparation | Local release verified. Independent company acceptance pending |
| 35 | Public interactive portfolio demo | [Live on GitHub Pages](https://shivamsahucode.github.io/clientops-demo/). Anonymous browser tests passed |
| 36 | Real-world autonomous bug resolution | Local JavaScript release experiments. Independent customer validation pending |
| 37 | Open-source release and recruiter readiness | [Pre-publication audit](docs/release-readiness.md) completed for the source candidate. 11 runtimes scanned, 0 critical and 143 fixable high matches. Repository stays private |
| 38 | ClientOps-AI one-command Docker setup | [Local evaluation release](README.md#run-clientops-on-your-laptop) with generated credentials and an isolated dashboard |

## Phase 19 acceptance record

- Migration 015 stores tenant- and service-scoped revision snapshots. Admins can index approved Git sources. Investigators can search retained metadata.
- The live Chrome test rejected an unapproved repository, then indexed a local Git fixture with Python, JavaScript, TypeScript and Java. It verified file and directory counts, symbols, HTTP routes and a local import edge.
- After the second commit, one file changed, three were reused and one was removed. Searching for `reserve` returned the route and function line numbers. Another refresh reused all four files.
- Verification passed for 27 focused Python tests, 21 frontend regression tests and the [live browser scenario](docs/repositories.md#repeat-the-live-test).
- Refresh is initiated manually. Incremental parsing uses committed Git blob IDs. Search covers source identifiers and structural metadata. Java and JavaScript-family parsing is heuristic. Phase 24 verified a read-only clone of the configured GitHub repository and indexed 95 files.

## Phase 22 acceptance checks

- Reproduce a payment connection timeout and inspect HTTP 500, pool usage, deployment timing and parent-child paths.
- Link a customer report by trace ID. Distinguish earlier incidents from direct evidence.
- Count unique retained traces, show time-ordered observations, explain competing causes and identify missing or contradictory evidence.
- Verify an independent FastAPI reporting endpoint with a healthy request and a failed request, a trace-linked log, synthetic database and CPU measurements and signed local GitHub deployment fixtures.
- Run the [live checks](docs/commerce.md) and [telemetry tests](docs/telemetry.md). External company deployment and independent pilots remain future validation.

## Phase 23 acceptance record

- Migration 016 stores the latest outcomes per runtime for each indexed commit. Admins can run approved repositories from Applications → Explore code. A changed HEAD requires a refresh.
- The live Chrome test used a separate local inventory repository. It detected missing tests, refused a stale commit, reproduced a failing Python inventory test and stopped a deliberately slow Node test. The corrected revision passed Python unittest with a local wheel, Node.js with a local npm dependency and Java 17 compilation and execution.
- Tests checked the synthetic SQLite inventory and JSON fixtures, non-root execution, read-only root, network isolation and resource limits. Outcomes survived a dashboard reload. Docker reported no remaining Phase 23 containers.
- Verification passed for 32 focused Python tests, 21 frontend regressions and the [live sandbox scenario](docs/sandbox.md#live-regression).
- The local profile supports offline dependencies and fixed test entry points. External company repositories, more complex builds and dedicated isolation for hostile workloads still require validation before rollout. Phase 24 patch generation remains separate.

## Phase 24 acceptance record

- Migration 017 adds tenant-scoped PostgreSQL comparisons and decisions. The Applications dashboard connects an open alert to an indexed function and presents alternative patches, model explanations, estimated risks, before-and-after results and independent review controls.
- The live Chrome test used local Qwen 3.5 9B to generate two distinct inventory fixes and an integer regression example. The original failed. Each candidate passed its isolated regression and augmented suite in Docker. An unsupported security request escalated.
- A separate approver session saw both candidates. A mismatched digest was refused. The live comparison remains undecided. Approval, self-review prevention, failed verification, replay and stale revisions were tested with simulated identities. No code was applied or published.
- The configured GitHub reader separately fetched commits and deployments and indexed 95 files at revision 3d76b12267ab997276536a15f9d434a2f0a57d93. Only the synthetic repository ran through AI generation.
- 42 focused Python tests and 21 dashboard regression tests passed. [Repeat the live workflow](docs/dynamic-fixes.md#repeat-the-local-test).
- Current support requires a single numeric Python return expression, a matching service alert and a runnable unittest suite. Model-proposed expected behavior needs human validation. Broader QA belongs to Phase 25.

## Phase 25 acceptance record

- Each new Python candidate and checkout recipe has a before-and-after report tied to the patch digest. Approval requires current evidence. Existing comparisons without that report need fresh verification.
- The live inventory test on Chrome exercised Qwen, Docker, SQLite, PostgreSQL and the independent review UI. The original failed two unit tests, the integration test, the WSGI API contract and the generated regression. Both corrected candidates passed all ten report rows. The fixture covered two of two executable lines in the edited module.
- A deliberate contract failure blocked both candidates despite passing regressions. A synthetic credential was flagged before generation. A mismatched digest was refused. No live approval was granted. The configured GitHub reader separately indexed 117 files at 18dc462 without writing to GitHub.
- 60 focused Python tests passed, including both checkout recipes in Docker. All 21 dashboard regression tests passed. [Repeat the live scenario](docs/quality.md#repeat-the-live-test).
- Scope is the supported Python patch and checkout workflows. Integration and contract tests are supplied by each repository. Absent categories are disclosed. Performance is a local microbenchmark, dependency checks measure installed compatibility and secret detection uses patterns. Production load tests and broader security review remain separate.

## Phase 26 acceptance record

- Approvers refresh existing draft receipts through GitHub GET requests. PostgreSQL stores the observation under tenant isolation. The review queue, PR detail and incident timeline show lifecycle changes. Comment links keep the original content on GitHub.
- Live Chrome and Keycloak test on PR #1 confirmed an open draft, pending review and unchanged head at 96080811ad61. Reload verified persistence. The reader lacks pull request access. The explicit approver option read PR metadata using the separate publisher. Checks and commit statuses returned HTTP 403 and the dashboard reported unknown CI. Deployment listing succeeded using the reader.
- Simulated GitHub responses exercised requested changes, comment links, CI failure, closure, merge, deployment, manual checkout confirmation and stale approval rejection through the local API and PostgreSQL. Chrome replayed those results. The transaction rolled back and the real draft remained unchanged. 63 focused Python tests and 21 dashboard regression tests passed.
- Final live acceptance requires reader permissions for pull requests, checks and commit statuses, an approved merge, a successful matching deployment and a recorded checkout retest. No hosted CI or GitHub writes were triggered. [Setup and repeatable tests](docs/pr-lifecycle.md).

## Phase 27 acceptance record

- The dashboard bell refreshes every 15 seconds. Personal read receipts, incident links, assignment and progress updates, role-filtered approval requests and escalations, and editable customer drafts are available. Draft edits are local to the page. No customer messages are sent.
- PostgreSQL queues new events transactionally. Background delivery runs with the browser closed. The north demo uses Mailpit. Optional company SMTP with STARTTLS and HTTPS messaging require explicit server configuration.
- Live Chrome test with Keycloak created a checkout support incident, assigned a team, verified automatic notification and read persistence, acknowledged and resolved the issue. Mailpit captured four matching messages. An approver and support user kept independent unread state. Support lacked restricted review notices and a south user could not see the north incident.
- A rollback-only PostgreSQL check simulated approval and escalation delivery, including one failed attempt and a successful retry. 67 Python and 21 dashboard regression tests passed. Company SMTP and HTTPS were tested with mocks only. External delivery remains unverified. [Setup and live test](docs/notifications.md).

## Phase 28 acceptance record

- Investigators and administrators can confirm diagnoses, enter corrections and retain prior assessments. Matching uses scoped signal and ticket-word overlap. Reusing guidance copies the steps and records the source. A human supplies the retest reference. No automatic execution or model training occurs.
- The Evaluations page derives an organization-specific dataset from the latest label per incident and counts accepted and rejected checkout and dynamic patch decisions. Local model comparisons retain model digest and prompt version. Alerts support free-text labels and are excluded from workflow verdict comparisons.
- Live Chrome and Keycloak test on two synthetic release cases verified an incorrect assessment, a superseding correct assessment, stale-write rejection, similar incident retrieval, reuse and persistence. The checkout alert showed the reduced connection pool diagnosis. Support and a different tenant were denied access. A rollback-only PostgreSQL test verified changes to both patch decision counts.
- The workflow and rules each matched both final labels. On the single case replayed through Ollama, Llama 3.2 and Qwen 3.5 9B both produced insufficient evidence after validation against an expected release configuration issue. These repeated fixtures test the feature and are too small to establish accuracy gains.
- 72 focused Python tests and 21 dashboard regression tests passed. [Setup, limitations and repeatable live test](docs/learning.md).

## Phase 29 acceptance record

- Live Settings and Keycloak checks covered authenticator enrollment, a new two-factor sign-in using a disposable account, revocation of a second browser session, access monitoring and tenant separation. The temporary identity was removed. Existing users retain their original factors. Mandatory enrollment for new registrations is opt-in and its setup path was mock-tested.
- Added per-process API quotas, generic validation errors, browser response headers, credential filtering, knowledge prompt and output checks, and stricter Docker IPC, core dump and file descriptor settings. Audit and delivery counters are tenant-scoped. Pattern matching has limited coverage.
- A local encrypted backup drill restored 78 incidents into a disposable PostgreSQL database. Tests re-encrypted four records, expired synthetic data and removed a test membership and organization on the copy. The copy was removed. Live credentials and workspace data were not rotated or purged.
- 94 Python regression tests, seven access tests and 21 browser regressions passed. The live Chrome test verified redaction, rejection of embedded instructions and monitoring. Rate limiting and idle expiration were tested in isolation. No paid services were used.
- [Operator guide and remaining controls](docs/hardening.md). App account removal preserves historical references. Keycloak and external data require separate handling. Backups cover the application database only. Deployment TLS, isolation, MFA enforcement, lifecycle policy and full recovery need independent review before onboarding companies.

## Phase 30 acceptance record

- Administrators and auditors can open Analytics for 7, 30 or 90 UTC days. The report covers all 13 management measures, a daily volume chart, team deadlines, recurring alert groups, sampled service reliability and configurable time and cost estimates. CSV and print-to-PDF use the same displayed snapshot.
- The live Chrome test added a synthetic support incident without a trace, confirmed the agent abstained, then acknowledged and resolved it. North's 30-day report showed 67 incidents, 64 open and three resolved. Average investigation time was 5.92 seconds across 24 reviewed runs. Mean resolution time was 2.53 seconds across three synthetic resolutions.
- Ten of 14 saved patch candidates passed. Root-cause agreement covered two human labels, approval covered one decision and abstention covered one completed alert job. These denominators are too small for business conclusions. The sample export assumes 15 minutes saved per reviewed case and INR 0 per day. Neither is measured.
- 97 Python tests and 21 dashboard regressions passed. Independent PostgreSQL queries checked totals, labels, decisions and timing. Tests also covered an empty tenant view, cross-tenant isolation, role restrictions, date filters, mobile rendering, CSV download and a three-page A4 PDF. [Metric definitions and repeatable tests](docs/analytics.md).

## Phase 31 acceptance record

[Installation, operations and recovery](docs/self-hosting.md) covers the Compose stack, Linux wizard, TLS reverse proxy, health checks, encrypted backups, upgrade and recovery scripts. The pilot uses existing hardware and local inference.

- Verified nine healthy core services on Docker Desktop with Linux containers. Tested the configuration wizard and shell syntax inside Linux.
- Exercised HTTPS sign-in with OTP, organization creation, a simulated release incident, Temporal investigation with four agents, reviewed release configuration diagnosis, analytics and a knowledge answer from local Ollama.
- Drilled four encrypted PostgreSQL dumps and recovered them into a fresh isolated database stack. Rehearsed an upgrade and verified the original incident survived. A second live run brought the reviewed total to two.
- Before site acceptance, run the installer on the target Linux host with site DNS and TLS, verify off-host recovery and test the dedicated sandbox engine if enabled. The optional sandbox image and Compose configuration were checked locally.

## Phase 32 acceptance record

[Capacity tests and measurements](docs/capacity.md) document worker scaling, Temporal queue limits, replica health checks, migration 021, UTC range filtering, static asset caching, Docker resource sampling and repeatable load and recovery tests.

- On an i5-13500H with 16 logical CPUs and 7.63 GiB available to Docker, 60/60 synthetic release investigations reached the expected verdict. Verified separate MFA sessions, cross-tenant denials and live analytics across 11 organizations with one registered app each.
- Three concurrent users with two workers completed 36 cases, including three queued during a worker outage. Maximum recovery time was 14.52 seconds. Steady investigation p95 was 4.67 seconds and dashboard API p95 was 111 ms.
- Four concurrent users with one worker completed two batches of 12 cases each. Dashboard API p95 was 131 and 160 ms. Restored all four databases in a separate drill after the first 36 cases.
- This establishes a short-run baseline. Extended soak, saturation testing and representative application traffic remain open before setting production limits.

## Phase 33 acceptance record

[Local pilot guide and review procedure](docs/pilot-testing.md) covers three new independent sample repositories and the original commerce system. All four diagnoses were checked in the live HTTPS dashboard with temporary MFA users.

- Express task session expiry (401), Spring Boot stock deduction (409) and FastAPI booking timeout (504) were reproduced through HTTP. The runner indexed committed routes, exported measured spans and verified contract mismatches. An unclassified replay detected HTTP 504 and withheld the probable cause.
- The original checkout lab reproduced INC-009 with a real pool timeout. Native OTLP traces showed payment HTTP 500 and exhaustion after a simulated pool limit reduction from four to one.
- Three bounded numeric configuration patches passed replay and boundary checks in isolated local working copies. Review notes and diffs stayed local. These examples use predeclared contracts and known faults.
- Still open are independent team consent, an unfamiliar external repository, a blinded fault trial, sandbox verification on that project and human approval for a draft GitHub PR.

## Phase 34 acceptance record

The [launch guide](docs/launch.md) links the [product page](https://127.0.0.1:18443/launch), two local video walkthroughs, installation, administrator and troubleshooting procedures, [OpenAPI snapshot](docs/openapi.json), four application examples, feature comparison and data-handling guidance.

- Company setup connects organization onboarding to application registration, a staging service and an optional simulated release investigation. Settings contains member feedback and an administrator review inbox. Migration 022 adds tenant-scoped feedback storage.
- Verified the upgraded local HTTPS pilot with two MFA accounts. Both videos played, expanded documentation fit a 375 px viewport and setup resumed after a reload. The sample investigation reached the expected verdict. Anonymous access and a secret-like submission were rejected. Another workspace could neither read nor acknowledge the feedback. Review status survived reload.
- This was a local upgrade and evaluation. Independent installation, operation and recovery by a consenting company remain pending. The product page is available on the pilot host only.

## Phase 35 acceptance record

[Interactive demo](https://shivamsahucode.github.io/clientops-demo/) · [Public source](https://github.com/shivamsahucode/clientops-demo) · [Build and testing guide](docs/portfolio.md)

- Published nine static files in a separate public repository at commit `df6881c21d7c4673bb80caebb3f4984f430c43a9`. The full application repository remains private.
- Verified all four scenarios, expandable trace evidence, agent analysis, patch comparison, simulated QA gating, both human review decisions and reset in Chrome locally and on the public site.
- Checked the 375 px mobile layout, three benchmark profiles, architecture diagram and both walkthrough videos. The anonymous browser test observed only same-origin GET requests.
- Interactive cases use synthetic data and local state. No backend, account, paid API, running laptop or live GitHub write access is needed. Analytics summarizes controlled Phase 32 runs.

## Phase 36 acceptance record

[Local repair lab](docs/repair-lab.md) · [Development dashboard](http://127.0.0.1:8000/#repair-lab)

- Ran five unmodified, digest-checked JavaScript releases through the authenticated dashboard. Upstream tests were adapted to Node's runner. The checks found two formatting defects. No reference patch or held-out test was provided to local Qwen. Behavioral rules and retry prompts were refined during development, so this is an exploratory evaluation.
- [ms 2.1.3](https://github.com/vercel/ms/tree/1c6264b795492e8fdecbc82cb8802fcfbfc08d26) rendered negative 1,500 ms as “-1 seconds”. The generated candidate produced “-1 second” and passed upstream regressions, 48 discovery inputs, 40 held-out inputs and an additional clean-copy sweep. The dashboard download matched the tested digest. Human review is pending.
- [bytes 3.1.0](https://github.com/visionmedia/bytes.js/tree/49ac709cb210af60e35957c069bb2cd07f335cfd) grouped fractional digits when formatting one byte as KB with four fixed decimal places. Proposals failed checks or repeated a rejected location. The lab escalated the case. The same property passed on 3.1.2. No failure was observed for the tested timestamps on postgres-date 1.0.4 or 1.0.7.
- Verified five reports after reload, blocked anonymous and concurrent requests, and checked the review gate. 110 backend tests passed with 48 skipped. All 21 frontend tests passed. No dependency changes, publication, merge or paid service. Blind Python and Java repairs, independent customer validation and human-approved publication remain open.
- Published the [interactive repair lab](https://shivamsahucode.github.io/clientops-demo/#repair) in [public demo commit f882b96](https://github.com/shivamsahucode/clientops-demo/commit/f882b96). Chrome verified the adapted formatter locally and on GitHub Pages. The original passed 84/88 checks and the candidate passed 88/88. All four incident walkthroughs, mobile layout, analytics, architecture and videos passed regression checks. The candidate still requires human review.

## Phase 37 — Open-source release and recruiter readiness

- Added the MIT license for original ClientOps code and retained the separate third-party notices.
- Added a recruiter walkthrough, real repair screenshot, architecture diagram and a Python-only preview that serves allowlisted public files on loopback.
- Tested the preview from a fresh checkout in Chrome. All four simulations and both review decisions passed. The candidate passed 88/88 comparisons against 84/88 for the original.
- Verified 110 backend tests (48 skipped) and all 21 frontend tests from an isolated checkout. Added the missing pretest build. Upgraded both Java samples to Spring Boot 4.2.1 and verified the expected HTTP 409 and 503 responses.
- Audited remote history, PR metadata, workflow logs, project settings and dependency metadata. See the [audit scope, findings and remaining publication decisions](docs/release-readiness.md).
- Decoded all 399 frames in the three silent recordings and checked 211 changed screens with local OCR and Gitleaks. No secrets were detected.
- Owner confirmed permission for original code, examples and recordings. Keep the original repository private. Prepared a separate local root commit with a noreply identity, no prior Git history and no GitHub remote.
- Updated the Java build dependencies, pinned action revisions and made hosted CI manual. Added [source checks](scripts/check_release.py) and a [local image check](scripts/check_images.py).
- Replayed the original shipping-fee PR on its approved parent in an isolated sandbox. The unpatched checkout returned `invalid_quote` and the proposed change passed with one charge. Fixed two outdated approval test fixtures.
- Rebuilt the services for an isolated deployment. The Windows launcher reached readiness on remapped loopback ports. Compose applied migrations through revision 022 and passed 162/162 backend tests with no skips. All 21 frontend tests passed.
- Verified MFA, session cookies, onboarding, a worker investigation and analytics on a disposable HTTPS dashboard. A controlled checkout failure produced trace data and the dashboard traced the payment failure to reduced database connection pool capacity after deployment.
- Verified Python, Node and Java in the offline sandbox. The rebuilt sandbox cleared its three critical matches. The optional Ollama service returned its version and model list. Model generation and GPU execution remain untested.
- Added a guard against using existing unmarked PostgreSQL clusters with the new Alpine image. Keep existing deployments on their original images until a verified backup has been logically restored and validated in fresh volumes.
- **Publication on hold.** Grype reported zero critical matches across 11 tested runtime images. The 143 high-severity matches with known fixes remain in Grafana OTEL LGTM (131) and Temporal (12). Build inputs are separate and still require clearance. See the [image scan and release gate](docs/release-readiness.md#deployment-image-review). Rebuild affected third-party binaries and recheck both build inputs and runtimes before publication. No visibility change or hosted CI run.

## Phase 38 — ClientOps-AI local Docker release

- Run ``docker compose -f laptop.yaml up --build -d --wait --wait-timeout 420`` from a clean source tree. The [quick start](README.md#run-clientops-on-your-laptop) covers sign-in, sample investigation and shutdown.
- Generate local TLS, owner and service credentials in project-scoped volumes. Restrict published traffic to 127.0.0.1 on port 28443. Keep the engine socket, personal environment files, remote credentials and paid APIs out of the stack.
- Tested on Windows with Docker Desktop and Linux containers. Verified first-password change, MFA, secure login, onboarding, a reviewed Temporal investigation, analytics and a restart with preserved state. Five release checks passed. Grype reported no critical or fixable high matches for the new initializer.
- Publish the reviewed educational source separately from private history. The Phase 37 production gate stays closed. The default stack includes Temporal and excludes Grafana. Cross-platform validation, model inference and automated sandbox execution remain outside this laptop verification.

## Detailed requirements from the supplied plan

The lists below describe scope and acceptance criteria. They are not completion claims.

### Phase 16 — Application and service management
Allow companies to register their own applications and microservices.

**For example**

~~~text
Organization: Example Technologies
│
├── Application: E-commerce
│   ├── Authentication Service
│   ├── Payment Service
│   ├── Inventory Service
│   └── Shipping Service
│
└── Application: Internal CRM
    ├── Customer Service
    └── Notification Service
~~~

**Implement**
- Application registration.
- Service registration.
- Multiple repositories.
- Service dependency mapping.
- Development, staging and production environments.
- Monitoring and repository associations.
- Application health dashboard.

**Acceptance** — ClientOps understands which applications and services belong to each company.

### Phase 17 — Real application telemetry collection
Companies need a way to connect their running applications to ClientOps.

**Implement**
- OpenTelemetry integration.
- Application instrumentation guides.
- Log collection.
- Metrics collection.
- Distributed tracing.
- Error tracking.
- Request correlation.
- Automatic service discovery.
- Sensitive data redaction.

**Initially support**
- Python/FastAPI.
- Node.js/Express.
- Java/Spring Boot.
Free tools: OpenTelemetry, Prometheus, Loki, Tempo, Grafana.

**Acceptance** — ClientOps can investigate real application failures using actual runtime evidence.

### Phase 18 — Real incident and alert ingestion
Currently, incidents are created manually.

**Implement automatic incident creation from**
- Customer support forms.
- Incoming emails through company-provided mail systems.
- GitHub Issues.
- Monitoring alerts.
- Application exceptions.
- Webhooks.
- REST APIs.

**Additional features**
- Incident deduplication.
- Severity classification.
- Priority assignment.
- Team assignment.
- Incident grouping.
- SLA tracking.
Free tools: FastAPI, Alertmanager, Mailpit for development, PostgreSQL.

**Acceptance** — Application failures and customer complaints automatically become incidents.

## Stage 2 — Build genuine AI intelligence

### Phase 19 — Repository ingestion and code understanding
Currently, ClientOps understands our predefined checkout application.

We need to give it the ability to understand unfamiliar codebases.

**Implement**
- Authorized repository cloning.
- Repository indexing.
- Programming language detection.
- File and directory analysis.
- Function and class extraction.
- API endpoint discovery.
- Dependency graph generation.
- Code search.
- Incremental indexing after commits.

**Free tools**
- Git
- Tree-sitter
- ripgrep
- PostgreSQL
- pgvector

**Acceptance** — ClientOps can locate relevant files, functions and dependencies inside a company's repository.

### Phase 20 — AI knowledge base and RAG
Build an organization-specific knowledge system.

RAG stands for Retrieval-Augmented Generation.

**ClientOps should retrieve relevant information from**
- Source code.
- Technical documentation.
- README files.
- Previous incidents.
- Previously approved fixes.
- Troubleshooting guides.
- Internal runbooks.
- Architecture documentation.

~~~text
Customer complaint
        ↓
Search company knowledge
        ↓
Retrieve relevant code and documents
        ↓
Provide context to local AI
        ↓
Generate evidence-based diagnosis
~~~

**Free tools**
- Ollama
- Local embedding models
- PostgreSQL with pgvector
- Python

**Acceptance** — The AI understands company-specific technical information while keeping organizations isolated.

### Phase 21 — Production AI investigation agents
This is one of the most important phases.

Currently, the primary investigation workflow uses deterministic rules. Our Llama experiments are separate.

We need to integrate local language models into the actual workflow.

**Implement**
- AI-powered diagnostic reasoning.
- Dynamic investigation planning.
- Evidence retrieval.
- Log interpretation.
- Code analysis.
- Root-cause hypothesis generation.
- Confidence estimation.
- Hallucination detection.
- Evidence citation verification.
- Abstention when evidence is insufficient.
- Human escalation.

**Potential local models to evaluate**

| Model family | Purpose |
| --- | --- |
| Llama | General reasoning |
| Qwen Coder | Code understanding |
| DeepSeek Coder | Code analysis |
| Local embedding models | Semantic retrieval |

We will select models based on hardware capacity, evaluation results and commercial licensing suitability.

**Acceptance** — ClientOps can investigate previously unseen incidents without requiring a predefined diagnosis for every failure.

### Phase 22 — Advanced root cause analysis

**Improve the investigation system to correlate**
- Customer complaints.
- Application logs.
- Failed requests.
- Database performance.
- Recent deployments.
- GitHub commits.
- Infrastructure health.
- Service dependencies.
- Historical incidents.

**Example**

~~~text
Customer cannot complete checkout
                ↓
Payment API returned HTTP 500
                ↓
Database connection timed out
                ↓
Connection pool exhausted
                ↓
Recent deployment changed pool configuration
                ↓
Probable root cause identified
~~~

**Implement**
- Incident timelines.
- Deployment correlation.
- Dependency analysis.
- Impact assessment.
- Multiple root-cause hypotheses.
- Contradictory evidence detection.

**Acceptance** — ClientOps explains why an incident happened and provides supporting evidence.

## Stage 3 — Make automated remediation dynamic

### Phase 23 — Dynamic sandbox environments
Our existing sandbox supports the local commerce application.

Extend it to support authorized company repositories.

**Implement**
- Repository-specific disposable environments.
- Python dependency installation.
- Node.js dependency installation.
- Java build support.
- Test database creation.
- Synthetic test data.
- Resource limits.
- Execution timeouts.
- Network isolation.
- Automatic cleanup.
- Protection against untrusted repository code.
Free tools: Docker Engine, Linux containers, pytest, Jest, Maven, Gradle.

**Acceptance** — ClientOps can reproduce supported customer application bugs without modifying production systems.

### Phase 24 — AI-powered dynamic code fixing
Currently, ClientOps generates fixes using predefined recipes.

**Implement**
- AI-generated candidate patches.
- Relevant file selection.
- Context-aware code modification.
- Regression test generation.
- Multiple candidate generation.
- Patch comparison.
- Risk classification.
- Change explanations.
- Restricted file modification.
- Human escalation for unsupported changes.

**Example**

~~~text
Incident identified
        ↓
Relevant function located
        ↓
Local coding model generates a candidate fix
        ↓
Sandbox executes regression tests
        ↓
Candidate passes verification
        ↓
Human approval requested
~~~

**Acceptance** — ClientOps can propose fixes for previously unseen supported bugs.

AI-generated patches must remain subject to verification and human approval.

### Phase 25 — Advanced automated QA
Expand QA beyond our existing predefined regression tests.

**Implement**
- Unit testing.
- Integration testing.
- Regression testing.
- API contract testing.
- Static code analysis.
- Dependency checks.
- Code coverage.
- Performance regression checks.
- Secret detection.
- Before-and-after test comparison.

**Free tools**
- pytest
- Jest
- Playwright
- Ruff
- ESLint
- Bandit
- Coverage.py

**Acceptance** — Every proposed patch receives a detailed verification report before approval.

### Phase 26 — GitHub PR lifecycle management
We have already implemented draft PR creation.

Now extend it to track what happens afterwards.

**Implement**
- Draft PR status tracking.
- Review status tracking.
- Reviewer comments.
- Requested changes.
- CI result visibility.
- Detection of code changes after approval.
- Merge and closure detection.
- Approval invalidation when the patch changes.
- Incident and PR synchronization.
- Post-deployment verification.
Use read-only status checks and company-provided infrastructure. Keep hosted CI disabled where it could incur charges.

**Acceptance** — ClientOps tracks an incident from its creation through the verified resolution of the underlying problem.

## Stage 4 — Build enterprise functionality

### Phase 27 — Communication and notifications

**Implement**
- In-app notifications.
- Incident assignment notifications.
- Approval requests.
- Escalation notifications.
- Customer response drafts.
- Incident progress updates.
- Email notifications using company SMTP.
- Optional company-provided messaging integrations.
Free tools: WebSockets, Mailpit, SMTP, existing database.

**Acceptance** — Teams receive relevant updates without constantly checking the dashboard.

### Phase 28 — Continuous learning and feedback
Allow ClientOps to improve using verified historical outcomes.

**Implement**
- Correct and incorrect diagnosis feedback.
- Accepted and rejected patch tracking.
- Human correction storage.
- Similar incident retrieval.
- Successful solution reuse.
- Prompt versioning.
- Model comparison.
- Automated evaluation datasets.
- Organization-specific memory.

**Acceptance** — ClientOps becomes more useful as a company investigates additional incidents.

We will keep customer knowledge isolated and avoid automatically training on private customer data.

### Phase 29 — Enterprise security hardening
Before onboarding real companies, we need to strengthen security throughout the platform. Essential controls should also be implemented alongside every earlier phase.

**Implement**
- Multi-factor authentication.
- Credential encryption and rotation.
- Session management.
- Stronger tenant isolation.
- Audit trails.
- API rate limiting.
- Sensitive information redaction.
- Data retention policies.
- Backup and recovery.
- Prompt injection protection.
- Sandbox hardening.
- Account and organization deletion.
- Security monitoring.
Free tools: Keycloak, OPA, OpenBao, PostgreSQL, Linux security controls.

**Acceptance** — A hardened system suitable for controlled company pilots, subject to security review.

### Phase 30 — Enterprise analytics and reporting

**Implement a management dashboard showing**
- Total incidents.
- Open and resolved incidents.
- Average investigation time.
- Mean time to resolution.
- Root-cause accuracy.
- AI abstention rate.
- Successful patch percentage.
- Human approval rate.
- Recurring incidents.
- Service reliability.
- Team performance.
- Estimated engineering hours saved.
- Estimated infrastructure costs.
Support PDF and CSV exports.

Free tools: PostgreSQL, Grafana, React chart libraries, Python.

**Acceptance** — Companies can measure the actual business value of ClientOps.

## Stage 5 — Production deployment and real-world validation

### Phase 31 — Self-hosted production deployment
Because we have zero budget, I recommend making ClientOps a self-hosted product first.

Companies can install it on their own infrastructure.

~~~text
Company infrastructure
│
├── ClientOps Dashboard
├── ClientOps API
├── AI Investigation Agents
├── Local LLM
├── PostgreSQL
├── Temporal
├── Keycloak
├── Monitoring Services
└── Sandbox Workers
~~~

**Implement**
- Production Docker Compose configuration.
- Linux installation script.
- Environment configuration wizard.
- HTTPS configuration.
- Reverse proxy.
- Database backups.
- Health monitoring.
- Upgrade scripts.
- Disaster recovery procedures.
- Installation documentation.
Free tools: Docker Engine, Caddy or Nginx, PostgreSQL, Linux, Ollama.

**Acceptance** — Companies can install ClientOps on their own servers without requiring us to pay for cloud hosting.

### Phase 32 — Performance, reliability and scalability
Test ClientOps under realistic workloads.

**Implement**
- Concurrent incident investigation.
- Multi-organization load testing.
- Database optimization.
- Worker scaling.
- Queue management.
- Caching.
- Failure recovery testing.
- Memory and CPU monitoring.
- Long-running stability testing.
- Backup restoration testing.
Free tools: Locust, k6, Prometheus, Grafana.

**Acceptance** — We understand how many users, applications and incidents the platform can reliably support on specific hardware.

### Phase 33 — Real-world pilot testing
Before approaching paying customers, test ClientOps with multiple independent applications.

We can build three additional sample projects ourselves.

| Application | Technology | Example problems |
| --- | --- | --- |
| E-commerce | Python/FastAPI | Payment and checkout failures |
| Task management | Node.js/Express | Authentication and API errors |
| Inventory management | Java/Spring Boot | Database and stock synchronization errors |
| Booking platform | Python or Node.js | Timeout and reservation conflicts |


**Test whether ClientOps can**
- Connect unfamiliar repositories.
- Understand different architectures.
- Collect real telemetry.
- Detect unknown failures.
- Diagnose root causes.
- Generate candidate fixes.
- Verify patches.
- Produce human-approved draft PRs.
Then conduct a controlled pilot with a consenting development team.

**Acceptance** — Evidence that ClientOps works beyond our original demo application.

### Phase 34 — Product launch preparation

**Implement**
- Company onboarding wizard.
- Product documentation.
- Installation guide.
- API documentation.
- Administrator guide.
- Troubleshooting documentation.
- Demo videos.
- Sample applications.
- Feature comparison.
- Privacy and data-handling documentation.
- Product landing page.
- Customer feedback system.

**Acceptance** — A product that another company can independently install, configure, evaluate and operate.

### Phase 35 — Public interactive portfolio demo

**Goal** — Give recruiters a public link that works while the development host is offline.

- Simulate checkout, tasks, inventory and booking incidents through trace analysis, patch review, test replay and a human decision.
- Explain the self-hosted architecture and distinguish historical measurements from simulations.
- Keep the source application private and publish only reviewed static assets on free GitHub Pages.

**Acceptance** — An anonymous visitor can complete the interactive flow, view the architecture and play walkthroughs on the public URL without access to a real workspace.

### Phase 36 — Real-world autonomous bug resolution

**Goal** — Find genuine behavioral failures in unmodified releases without supplying a reference patch. Generate a candidate, reproduce the failure, and independently verify the change before any human decision.

- Pin upstream source and corresponding tests. Run an offline baseline, property checks, automatic failing input isolation and held-out validation.
- Record failed proposals and allow a bounded retry at a different location. Preserve the tested diff and digest for human review. Keep changes out of installed packages.
- Extend evidence to independent Python and Java projects and a consenting team's private repository. Require human approval before creating any draft PR.

**Acceptance** — Reproducible repairs across unfamiliar projects, regression evidence, independent review and measured outcomes. Separate benchmark results from customer adoption.
