# Phase 24 · Local AI fix comparisons

See [Phase 25 automated QA](quality.md) for the required sandbox rebuild and approval checks.

## Run a comparison

1. Start ClientOps with migration 017, the [offline Python sandbox](sandbox.md) and local Ollama running on 127.0.0.1 port 11434. The coding workflow uses the installed qwen3.5:9b model and rejects remote model entries. It never downloads a model or contacts a paid inference service.
2. Register and [index an authorized repository](repositories.md). Keep its reader available for generation and approval. Make sure the Python unittest suite runs in the sandbox.
3. Submit a support report for the exact service and environment. Include the affected function name and a concrete example of the expected behavior. Never include secrets. The service must have an open alert.
4. In Applications, select the application and environment. Under the repository, open **AI fixes and review**. As administrator, choose the alert and select **Generate and test fixes**. Keep the page open while the synchronous request runs. Refresh proposals if you return later.
5. An independent approver opens the same panel. Inspect the original behavior, generated example, both diffs, explanations and test results. An approver can select one verified candidate, reject the comparison or escalate. Reviewers may escalate. Approval records a local decision only. It does not apply a patch, create a branch, publish a PR or close the incident.

## Scope and safeguards

The index ranks symbol names against the alert title. Ambiguity or a missing target requires manual review. Only a top-level Python function with one numeric return statement and one to five positional parameters is supported. The model receives the sanitized alert title and a normalized function signature and expression. It proposes integer test data and two or three alternative return expressions. ClientOps constructs the test and patch itself.

A syntax allowlist limits expressions to parameters, small integers, arithmetic, comparisons, conditional expressions and min, max or abs. Sensitive path and symbol patterns, decorators, arbitrary imports, file selection by the model, existing tests and changes outside the selected line are excluded. A new regression test may be added only at the reserved unused path. These filters cannot establish business safety. Low risk denotes basic arithmetic, while branches, calls, floor division and modulo are medium risk. Explanations and expected results are model suggestions that require independent review.

The original isolated regression must fail, and the existing suite must run. Each distinct accepted candidate must pass the isolated regression and the augmented suite in fresh containers using the same image. No passing candidate means escalation. The generated test and selected source are isolated for the focused check, so modules requiring additional import dependencies may not qualify. The model can still infer an incorrect requirement. Check the expected result against a trusted specification.

PostgreSQL stores repository-scoped comparisons and digests under tenant row-level security. Only the current indexed revision's latest ten comparisons are displayed. Approval rechecks the authorized Git HEAD, active alert, requester separation, role, proposal, revision, verification and exact digest. Decisions are final for the comparison. Removing the repository index cascades to its comparisons. The legacy publication workflow is separate.

## Repeat the local test

    node frontend/repository-live.mjs --fixes

Add --github to also index the configured north environment repository read-only. The test requires an unused north demo mapping. It creates a synthetic inventory repository, confirms an unsupported ticket escalates, uses the real local model, runs Docker verification and opens a separate reviewer session. It checks refusal of an invalid digest without approving any proposal. The mapping is removed at the end. To exercise a real approval, keep an authorized source configured for your own application. The demo remains viewable but its temporary source must be reauthorized before approval.

    .\.venv\Scripts\python.exe -m unittest tests.test_dynamic_fix tests.test_fix_review
