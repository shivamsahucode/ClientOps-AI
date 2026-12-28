# Phase 25 · Automated QA

Every new Python patch comparison and checkout recipe includes a digest-bound verification report. No hosted runner, paid model or remote dependency scanner is required.

## Setup

Build the updated [sandbox image](sandbox.md) from the repository root before generating new proposals. The image name stays compatible with Phase 23. Earlier images lack the QA probe and cannot supply a valid report.

    docker build -t clientops-sandbox:23 sandbox
    .\clientops.cmd

Start local Ollama with the model described in [dynamic fixes](dynamic-fixes.md). In **Applications**, choose the service and open **AI fixes and review**. Each candidate includes an Automated QA table. The same table appears in checkout patch verification. Generating a comparison does not approve or apply changes.

## What the report measures

| Check | Evidence and decision rule |
|---|---|
| Unit tests | Python unittest cases outside the categories below. Existing tests must retain their counts and pass after the change. |
| Integration tests | Include integration in the module, class or test name. The live fixture reads the seeded SQLite inventory and verifies the result through the patched function. |
| API contracts | Use contract in the test identifier. The fixture calls a WSGI application in process and checks status, JSON content type and response data. Other applications supply their own contract assertions. |
| Regression | A generated example must fail on the original and pass both in isolation and in the augmented candidate suite. |
| Static analysis | Python compilation, restricted edit validation and AST checks on the edited module and proposed test. Findings include dynamic evaluation calls, tuple assertions and literal division by zero. |
| Dependencies | The offline runner checks installed Python package compatibility with pip check, including local wheel dependencies. No CVE database or online lookup is used. |
| Line coverage | The probe traces executable lines of the edited module during test discovery and execution. The changed return line must execute and the covered fraction cannot decrease. This is not branch or whole-project coverage. |
| Performance | Measure the median elapsed time per call over seven batches of 2,000 calls with the regression inputs. Block if the candidate exceeds both three times the original and 5 microseconds per call. This is a local microbenchmark, not a load test. |
| Secret scan | Check the alert and bundled Python and requirements text before model generation using known credential patterns. Escalate matches without recording the matched value in QA. Check the proposed source and regression again. Hidden files, binary wheels and unrelated repository files are outside this scan. |
| Environment | Require the same local image across all runs, a successful candidate suite and valid numeric evidence. |

A category with no tests on either side is marked **Not supplied**. It contributes no passing evidence. At least one existing test category must be supplied. Missing, skipped or failed tests within a supplied category block eligibility. No raw test output or source credentials are needed for the report. Repository-controlled tests can misrepresent their own results. Human review remains required.

The original checkout recipes use a separate trusted harness. It exercises the shipping unit, checkout with SQLite-backed payments, expected response fields and values, failure reproduction, pip compatibility, static checks and secret patterns. Its coverage counts executed lines in the edited function. The checkout benchmark uses seven complete exercises and a 5 millisecond floor. Changing the number of lines in the recipe can change the coverage denominator.

PostgreSQL retains reports alongside existing patch evidence. The approval endpoint checks the report version, digest and check outcomes. Comparisons from earlier versions need new verification. A historical approval or an old passing flag does not supply new evidence.

## Repeat the live test

    node frontend/repository-live.mjs --qa

Use the same north demo prerequisites as the [repository browser test](repositories.md). The script tests synthetic credential detection, a deliberately broken contract, an unsupported request and a successful comparison on a new revision. It checks the separate approver view without granting approval. Add --github for an optional read-only refresh of the configured repository. The test removes its temporary local source mapping and retains the indexed test application and reports.

The passing and blocked screenshots are stored locally under .tools/qa-passed.png and .tools/qa-blocked.png.
