# Phase 23 · Disposable repository tests

## Setup

Use the existing Linux Docker engine on the ClientOps host. Prepare the runner once from the trusted sandbox directory in this project. Rebuild after changing the runner or base images. The first build needs the public base images, signed Alpine packages and npm registry. Test containers still run with networking disabled.

    docker build -t clientops-sandbox:23 sandbox
    .\clientops.cmd

The launcher applies database migrations including 016. Rebuild the image for the [Phase 25 QA probe](quality.md) before generating patch proposals. The API never builds a repository Dockerfile or pulls an image during a test. Keep the local Docker daemon and image tag under trusted operator control. The build uses existing hardware without hosted CI or a paid service.

## Run an approved revision

Follow [repository setup](repositories.md) to authorize and index a Git source. In Applications, select the application, environment and service. Open **Explore code**, review the commit, choose a runtime and select **Run sandbox**. An administrator can run tests. Investigators can read the latest outcomes through repository search.

The service rechecks the source and compares the default branch HEAD with the indexed commit. A mismatch requires a refresh. Each run reads regular committed files into memory and supplies a bounded bundle through standard input. Uncommitted work, Git metadata, hidden paths, symlinks, node_modules and unsupported files are excluded. Input is limited to 2,000 files and 24 MB after cloning. Source access for the clone is separate from the offline test process.

## Supported profiles

| Runtime | Test convention | Offline dependencies |
|---|---|---|
| Python 3.12 | Standard unittest discovery in tests/ if present, otherwise the project root | Optional requirements.txt with compatible wheels committed under vendor/. No registry or source builds |
| Node.js 22 | Node test runner on .test or .spec JS, CJS or MJS files, or JS files under test/ or tests/ | Optional package.json and package-lock.json. Use local file dependencies or archives in vendor/. npm runs offline with lifecycle scripts disabled |
| Java 17 | Compile committed Java sources with javac and run a default-package SandboxTest main class with assertions enabled | Optional vendor/*.jar. Annotation processing is disabled. Maven and Gradle builds are outside this profile |

Each container starts with a new SQLite database at CLIENTOPS_TEST_DB and a JSON fixture at CLIENTOPS_SEED. Both contain one inventory record with id 1, SKU demo-item and stock 4. Applications must use these fixtures explicitly. Production data and database credentials are never supplied by ClientOps.

## Isolation and results

The test process runs as UID 10001 with a read-only root, dropped capabilities, no new privileges, no host mounts, no external network and 128 MiB of temporary storage. Limits are one CPU, 512 MiB of memory and 64 processes. The 25-second budget covers setup and tests. The host caps the Docker run command at 35 seconds, verifies container removal and fails closed if cleanup cannot be confirmed. Cloning, image inspection and cleanup have separate time limits. Two execution slots are shared with checkout remediation per API process.

The dashboard stores one outcome per runtime and revision. Changing the indexed commit clears previous results. The API stores status, input count, elapsed time, image ID, revision, finish time and cleanup confirmation. Raw command output is discarded. A command failure may indicate an error in the test harness. A passing command alone cannot establish test quality.

Use only approved repositories on this development installation. Code and dependencies run inside Docker and can manipulate their own outcomes. Containers share a kernel. Run hostile workloads only after separate security review and stronger isolation on dedicated infrastructure. Never commit credentials to test sources.

## Live regression

With the stack ready and the north demo mapping unused, run the following from the repository root.

    node frontend/repository-live.mjs --sandbox

This creates an isolated local Git fixture, verifies authorization and indexing, rejects a stale revision, tests missing tests and a deliberate inventory failure, times out a slow Node test and validates all three profiles on the corrected revision. It checks isolation, offline dependencies, database fixtures and persisted outcomes after a browser reload. The browser test removes its temporary source authorization. The test app remains searchable and a new run creates another fixture. To inspect remaining containers, run the following.

    docker ps -a --filter label=clientops.phase=23
