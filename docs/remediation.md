# Verify a checkout patch

Start the [GitHub-linked checkout build](github.md) and secured ClientOps stack. The API process needs local Git, Docker Desktop with Linux containers, and the trusted clientops-commerce:local image. Use the same repository checkout as the build. Apply the latest Alembic revision with `python -m alembic upgrade head`. Restart OPA and the API after upgrading.

For a self-service organization, use [workspace remediation](workspaces.md#workspace-remediation). The following instructions cover the seeded north account.

1. Submit INC-005 or INC-006 in the [checkout lab](http://127.0.0.1:19000/) using the north key.
2. Sign in to the [console](http://127.0.0.1:8000/) as a north investigator or administrator. Start a live investigation with the trace ID.
3. Once reviewed, select **Generate and verify patch**. Inspect the before and after results, citations, base commit, proposed diff and digest. Payment changes are flagged for additional review.

The signed-in console sends POST /incidents/{case_id}/remediation with no command, path or source input. OPA checks the dedicated remediate action. The host runs three deterministic functions synchronously after the Temporal investigation. This step has no durable retry loop. A successful call stores the report and one timeline event in a single transaction. Repeating the request returns the saved report. Concurrent calls can duplicate computation but the database keeps only one candidate per run. A missing build link, unsupported failure, unmatched source hash or failed verification blocks publication.

## Evidence and QA

The reproduction step checks the saved critic citations against tenant, trace, log, span and GitHub evidence. It reads commerce/app.py from the referenced local Git object and requires the reviewed source digest in clientops/remediation.py. A new app version needs source review and an updated digest before execution. The generated test specification records the fault and expected outcome, charge count and attempt count. Both runs use the same specification.

| Fault | Required reproduction | Candidate | Required result |
| --- | --- | --- | --- |
| INC-005 | Lost acknowledgement and two charges | Reuse the order key | Two attempts and one charge |
| INC-006 | Quote rejected before payment | Accept a nonnegative integer shipping_fee | Correct total and one charge |

Patch generation is limited to exact edits in the reviewed payment or checkout function. QA checks syntax, compares the rest of the syntax tree, checks the dependency installation with pip check, and exercises legacy and current checkout, missing configuration and disabled shipping. Quote checks include unknown fields and invalid fee values. The project suite also checks that the generated diff applies to the index. No working tree, GitHub branch or live service is patched.

## Isolation and limitations

The two runs use separate non-root containers from the same local image ID. Docker networking is disabled, capabilities are dropped, the root filesystem is read-only, and temporary writes use a small memory filesystem. Each run has a 30-second host timeout, CPU, memory and process limits. There are no host mounts or application credentials in the request. The runner loads reviewed source from stdin, calls the real checkout, payment and shipping functions locally, uses a fixed inventory response and simulates payment storage in SQLite. It stubs telemetry. These checks do not establish production database or network behavior.

Use this only on a trusted development host. The API has Docker access and trusts the image and local harness. It limits concurrent verification to two per process. This is a restricted lab for reviewed code. It is unsuitable for executing arbitrary repository code. The sandbox leaves the candidate for a [separate human decision](approvals.md).

Run the [complete suite](commerce.md#verification) with CLIENTOPS_TEST_COMMERCE enabled. CI runs the same Docker checks in its commerce job.
