# Human review and GitHub draft pull requests

Use the secured [console](http://127.0.0.1:8000/) with PostgreSQL or Temporal. Apply `python -m alembic upgrade head` (revision 008) and restart OPA and the API. SQLite has no publication routes.

## Review

1. Generate a [verified candidate](remediation.md) from a north or [workspace trace](workspaces.md#workspace-remediation). Use a build linked to the current private repository's main commit. The API needs that Git object locally.
2. In a separate browser profile, sign in with Keycloak and open **Approvals**. Inspect the original ticket, diagnosis, evidence, failure and control checks, risk, target, diff and digest. Treat ticket text as untrusted. The payment scenario is high risk. Check charge reconciliation before approval. For shipping, check amount semantics and compatibility.
3. A reviewer or approver can **Escalate** with a reason. This flags the patch in the queue and records a timeline event. It sends no external messages. Administrators and auditors have read-only queue access.
4. Only an approver can **Reject**, **Request revision** or **Approve and create draft PR**. Rejection and revision requests require a note and are final for that patch. A revised candidate requires a fresh investigation, sandbox verification and decision. A Temporal investigator recorded as the delegating subject cannot approve their own run.
5. Approval writes a durable decision then immediately attempts publication. If disabled or interrupted, the approval remains pending publication. Inspect the audit trail, correct the cause and use **Retry draft creation**. No background retries or automatic merges run.

## Enable publication

Use a separate fine-grained token limited to the configured private repository. The [Git data endpoints](https://docs.github.com/en/rest/git/refs#create-a-reference) require Contents read and write. The [pull request endpoints](https://docs.github.com/en/rest/pulls/pulls#create-a-pull-request) require Pull requests read and write. Check that the repository's GitHub plan supports private drafts and its branch rules permit clientops/* branches.

For a self-service workspace, use the uppercase organization identifier in place of NORTH in the following settings. Set CLIENTOPS_NORTH_GITHUB_PR_TOKEN_FILE in the API process environment to a private file containing the token, or set CLIENTOPS_NORTH_GITHUB_PR_TOKEN in the ignored local .env file. Keep CLIENTOPS_NORTH_GITHUB_TOKEN read-only for evidence collection. The publisher never falls back to the reader token. Keep credentials out of tickets and notes. The local host and its filesystem are trusted. Protect main with repository rules independently of this demo.

The publisher uses the GitHub REST API to create a tree changing only commerce/app.py, a commit with the reviewed parent, and a new clientops/{patch_id} ref. It verifies the parent and tree, rechecks main, then requests a draft targeting main. Only a matching open draft is accepted on retry. It never force-pushes, deletes a branch, merges or deploys. GitHub writes are separate requests. If publication fails midway a branch may remain. Inspect it before retrying. A moved base requires fresh evidence. GitHub can trigger its own workflows on pushes or PRs. The lab deliberately injects checkout faults, so review how a proposed repair will affect the fault tests before merging anything.

## API and audit

GET /reviews lists up to 50 candidates at a time with an offset parameter. GET /incidents/{case_id}/patches/{patch_id} returns the review packet and its binding. POST to the same path with /decision appended, supplying the exact binding, a decision of approved, rejected, revision_requested or escalated, and a note. POST to /draft with the binding alone retries an approved publication. Use the console's same-origin authenticated session. Approval and retry are consequential writes.

The API verifies the stored GitHub evidence and regenerates the diff from approved source before publication. It rejects mismatched bindings, changed QA results, stale revisions and unrelated branches. PostgreSQL serializes decisions per patch and stores one final bound decision and one draft receipt. An approved response with publication_error indicates no draft was confirmed. A draft_created response includes the GitHub URL and head SHA. Tests use isolated databases and simulated GitHub writes.
