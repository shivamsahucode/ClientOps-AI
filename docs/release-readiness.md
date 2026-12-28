# Phase 37 release audit

**Phase 38 status — educational source release, production deployment blocked.** The Phase 37 review below records the earlier private candidate. The original repository stays private. The [public portfolio](https://shivamsahucode.github.io/clientops-demo/#repair) has separate history. This report covers private main at `4ffd221`, the advertised remote refs at review time and the local Phase 37 changes. No hosted CI jobs or visibility changes were requested by the audit.

## What was checked

| Area | Evidence and limits |
| --- | --- |
| Repository history | A fresh mirror contained two branches, the PR head and a synthetic merge ref. Gitleaks 8.30.1 reported 24 commits scanned and no matches. Git listed 25 commits including the merge. A separate review of reachable blobs checked sensitive filenames, personal path and email patterns and embedded URL credentials. The URL match was a hardening test fixture. |
| Identity | Commit metadata contains a non-noreply email. Changing future Git settings does not change previous commits. The address is omitted here. |
| Media | Reviewed 16 sample frames per recording and the new screenshot. Decoded all 399 frames across three WebM recordings. Local OCR processed 211 changed screens at source resolution. Gitleaks found no matches in extracted text. Long strings were consistent with demo identifiers and digests. There were no audio streams. OCR and change detection can miss small or brief details. |
| GitHub | One open PR, four workflow runs, no repository Actions secrets or variables, environments, artifacts, caches, releases, deploy keys, webhooks or self-hosted runners were reported. Gitleaks returned no findings on the retrieved PR metadata, reviews, comments and logs. |
| Automation | Both branches were unprotected. GitHub reported read-only default workflow permissions and unrestricted action selection. The candidate workflow now pins actions by commit and disables checkout credential persistence. Two previous runs failed on the PR revision `96080811` during Compose verification and unit tests. Two earlier runs passed. These runs do not validate current main. |
| Dependencies | OSV returned no matches for 346 distinct package/version queries from pinned Python requirements, the frontend lock and the local Node sample lock. This includes local cache entries and does not cover every possible installation. |
| Java | The original packaged inventory sample had advisory matches for 12 libraries. Both JDK 21 samples were rebuilt with Spring Boot 4.2.1. OSV returned no matches for the 34 packaged libraries in each. Inventory still returns the deliberate 409 with a stock delta of 2. The telemetry sample verified its 503. Build tools and cached artifacts are separate from packaged runtime libraries. |
| Attribution | The adapted formatter includes [its MIT notice](../portfolio/ms-LICENSE.txt). The Pages builder copies the Inter license alongside the font. Python metadata includes MPL and LGPL packages. The frontend lock includes LGPL, OFL and CC-BY declarations. Preserve notices and review any redistributed bundles separately. |

## Clean checkout results

A separate single-branch checkout used an existing Python 3.12 interpreter because the system launcher detected only 3.14. A fresh virtual environment installed the development requirements and passed pip check. Of 158 backend tests, 110 passed and 48 skipped. After npm ci the dashboard tests initially failed because the static export was absent. The new pretest build ran successfully and all 21 browser tests passed. TypeScript checking passed.

The [one-command preview](../README.md#preview-from-a-clone) passed all four simulations, both approval choices, mobile layout, videos, architecture, analytics and the repair comparison in Chrome. Requests for the checkout README and environment file returned 404. See the follow-up below for the isolated launcher run.

## Phase 37 follow-up

Java metadata included Apache, MIT, EPL, LGPL and GPL with Classpath Exception declarations. The embedded Spring Boot jar mode tool declares Apache 2.0. No third-party binaries or dependency caches were added by this review.

The maintainer confirmed ownership and permission to share the examples and recordings. Original code uses the [MIT license](../LICENSE). Third-party packages, images and build tools are fetched separately. The candidate contains source, sample media and notices. Keep the existing repository private so its author email, PR, job logs and historical refs stay out of the release.

### Verification record

- The Windows launcher reached its ready state in a disposable checkout with separate Compose project names, credentials, database volumes and remapped host ports. The host already had Python 3.12 available. This run did not test a stock Windows installation. The API used port 28000 while the test client used the original callback configuration for authentication checks.
- Replayed the three-line shipping-fee fix from PR 1 on its own parent revision. The regenerated candidate matched the PR file exactly. In network-disabled Docker checks the failure changed from `invalid_quote` to `ok` with one charge. The same transformation passed on current main. The historical CI run tested a changed demonstration baseline. The release retains the approved failing input so the repair exercise remains reproducible. The PR remains separate and unmerged.
- The isolated Compose run applied migrations through revision 022 and passed **158 of 158 tests** in 322.529 seconds, with no skips. It used the upgraded core services and the previous local commerce image set. A separate new Grafana stack passed all eight commerce tests. Three additional release-tool tests passed independently. These counts are separate from the 21 frontend checks.
- Fixed incomplete sandbox data in two review test fixtures. Both targeted tests passed. The real sandbox test still exercises the unmocked verification path.
- Both Java samples built with Spring Boot 4.2.1. OSV returned no matches for the 34 packaged libraries per sample. After updating two plugin dependency overrides, the Maven package build reported 70 distinct plugin coordinates per project with no OSV matches. Results apply to these resolved versions. Recheck after changes.
- The refreshed private mirror passed Gitleaks. Retrieved PR and workflow contents also passed a second scan for common personal email patterns. GitHub did not confirm private vulnerability reporting for the private repository. Configure a private channel on any new public repository before announcing it. The source workflow now requires manual dispatch. No hosted job was triggered and the existing repository settings are unchanged.

## Deployment image review

**Production deployment remains on hold.** The source and runtime checks are separate. The local Grype database was built on December 27, 2026. These are advisory matches for locally built Linux images. They do not establish exploitability. One vulnerability may match multiple packages. The release check fails on any critical match, a high match with a known fix, an unavailable image or an incomplete scan.

| Tested runtime | All matches | Critical | High with a known fix |
| --- | ---: | ---: | ---: |
| nginx TLS proxy | 18 | 0 | 0 |
| Keycloak on Java 21 | 37 | 0 | 0 |
| PostgreSQL 16 Alpine | 0 | 0 | 0 |
| Mailpit | 0 | 0 | 0 |
| OPA | 0 | 0 | 0 |
| Checkout | 35 | 0 | 0 |
| Self-hosted API and worker | 35 | 0 | 0 |
| Optional Ollama | 49 | 0 | 0 |
| Offline code sandbox | 41 | 0 | 0 |
| Temporal server and tools | 18 | 0 | 12 |
| Grafana OTEL LGTM | 339 | 0 | 131 |

Grype reported zero critical matches across 11 tested runtime images. The 143 high-severity matches with known fixes remain in Grafana OTEL LGTM (131) and Temporal (12). Build inputs are separate and still require clearance.

### Changes and verification

- The service Dockerfile applies signed Alpine updates at build time. The identity service copies the Keycloak distribution onto a Java 21 runtime. Its internal listener accepts bridge traffic. Published development ports stay on loopback.
- Temporal uses matching 1.30.10 server and PostgreSQL tools with the earlier bootstrap script and dynamic configuration. The legacy CLI, authorization plugin and Cassandra binaries are absent from the runtime. The remaining matches identify the Go standard library and networking modules inside compiled executables. Recheck a supported upstream rebuild and test schema migration, recovery and cancellation before adoption.
- The optional local model server uses the Ollama 0.40.26 binary and runtime libraries on a digest-pinned distroless base. A temporary loopback instance served the version endpoint and returned an empty model list. No model generation or GPU test was performed.
- A separate Red Hat UBI build stage applies signed glibc and shadow-utils updates to the telemetry filesystem. The telemetry image excludes the unused privileged eBPF agent. Remaining high matches include Go runtime and networking modules and Apache Thrift in upstream components. Review rebuilt component binaries before releasing. Updating the operating system alone cannot patch embedded Go dependencies.
- The sandbox uses Alpine Python, Node and Java and a separately installed tar 8.2.3 for npm. Offline, read-only containers passed small Python, Node and Java fixtures. The Node check exercised npm installation with an empty dependency list. Exercise real dependency sets before relying on tar compatibility for additional projects.
- On a fresh HTTPS pilot the browser verified MFA, secure cookies, onboarding, a worker investigation and analytics. An isolated checkout fault produced OTLP spans and the dashboard identified reduced payment connection pool capacity. The temporary logins were removed. The final isolated Compose run applied migrations through revision 022 and passed 162 of 162 backend tests without skips. All 21 dashboard tests passed.
- After the telemetry OS update the first standalone run lacked the Grafana viewer and failed two telemetry checks. Running the standard viewer setup and repeating the suite passed all eight commerce tests. The tested telemetry tag `clientops-observability:rpm37` and the rebuilt Compose tag had identical filesystem layers.
- The tested local tags for the application, checkout and sandbox were `clientops-selfhost:hard37`, `clientops-commerce:fixed37` and `clientops-sandbox:fixed37`. These are distinct from any previously cached user images. Rebuild before evaluating other tags.

### Existing PostgreSQL volumes

The new image initializes **fresh clusters only** and writes a marker after successful initialization. Before the upstream entrypoint can change ownership, the guard refuses a cluster with a PostgreSQL version file and no matching marker. A test with an unmarked volume returned exit code 78. Do not create the marker manually or delete the previous volumes.

Existing Debian installations must continue with their original images until migrated. Keep the previous deployment and a verified backup. Use separate volumes and a separate Compose project for the new stack. Restore logical dumps with the appropriate roles and test locale-sensitive ordering, indexes, tenant counts, access rules and Temporal state before cutover. No existing user data was migrated by the audit. Run the static portfolio preview for evaluation without changing the existing stack.

### Repeat the release gate

Run from the project root with a current Grype database, a Linux Docker engine and all build inputs available locally. Build the service images and application first. Use the actual installed server and sandbox tags. Use a new ignored report path for each run.

```sh
docker compose build
docker compose -f compose.commerce.yaml build
docker compose --env-file deploy/state/env -f deploy/compose.yaml --profile ai build
docker build -t clientops-sandbox:23 sandbox
python scripts/check_images.py --server clientops-selfhost:RELEASE_TAG --report .tools/image-review.json
```

The gate inventories both parent images and the resulting service images. A clean result on a rebuilt runtime does not clear its build inputs. Scan optional remote-engine builds under their own server tag. Keep raw package reports outside the public tree.

## Source publication procedure

1. Start from a separate, reviewed local tree with no remotes. Include only reviewed source paths and notices. Exclude environment files, generated reports, scanner caches and local databases.
2. Create one new root commit with a GitHub noreply identity. Do not import the private repository's history. Run `python scripts/check_release.py --snapshot` with Gitleaks available. Verify the printed tree against the candidate being reviewed. Run the check in a fresh checkout without generated state.
3. The maintainer authorized a separate educational source release with the deployment findings disclosed. Never toggle visibility on the original repository to publish this snapshot.

## Repeat locally

Use a new ignored destination for each mirror. Install a verified Gitleaks binary locally. Run from the private checkout with authenticated Git and keep raw output outside the release.

```sh
git clone --mirror https://github.com/shivamsahucode/clientops.git .tools/release-review.git
git -C .tools/release-review.git rev-list --all --count
gitleaks git --redact=100 --log-opts=--all .tools/release-review.git
git diff --cached --check
git diff --cached --name-status
```

Inspect untracked files separately. Re-run the [local test commands](../CONTRIBUTING.md) and [portfolio checks](portfolio.md). Query OSV using package coordinates only. Never upload repository contents or private reports to a public scanning service.
