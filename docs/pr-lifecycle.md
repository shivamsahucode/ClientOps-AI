# GitHub PR lifecycle

Open **PRs** at [the local dashboard](http://127.0.0.1:8000/#prs) and select an existing published checkout patch. Approvers can choose **Refresh GitHub**. Other review roles can inspect saved observations. Refresh is manual. The timestamp identifies the last successful observation. Changes between observations can go unseen.

## Access and cost

Apply migration 018 through the existing launcher. Scope the GitHub reader to the configured repository with read access to pull requests, issues, checks, commit statuses and deployments. An approver can explicitly select the existing separate publisher for pull request and discussion reads on that receipt. CI and deployment reads always use the reader. The lifecycle client sends only GET requests to GitHub. No workflow dispatch, hosted runners, new branches, merges or deployments are needed.

## Interpreting results

- Each receipt binds the tenant, incident, investigation, patch, repository, PR number and published head. An observed different head, changed branch name or changed base branch permanently invalidates the receipt for verification. The initial human decision remains in the audit history. Review a new patch before relying on changed code.
- Review votes apply to the observed head. Comment links open the original review, inline comment or discussion under GitHub access controls. Bodies stay on GitHub. The first 100 entries per list are inspected. Incomplete results are flagged. Missing review or CI coverage blocks verification. A successful query returning zero runs is allowed for repositories without hosted CI.
- The latest deployment for the configured environment must match the exact merge SHA and its latest status must be successful. The original head must have a current GitHub approval with no outstanding change request and clear CI. Retest checkout on that deployment using company infrastructure. Enter a non-sensitive retest record ID and confirm the result. This records an approver attestation after another GitHub check. ClientOps does not run a production purchase.
- The incident timeline records lifecycle changes and verified resolution separately from the investigation verdict. A later refresh removes current verification if prerequisites disappear. The historical event remains. An unavailable GitHub API leaves the last snapshot visible with its original timestamp.

## Repeat on the local demo

Run from the repository root with the stack started, Chrome installed and an existing valid draft receipt in north. The browser test refreshes the first receipt. The optional replay uses the real local database in a rollback-only transaction with simulated GitHub responses and displays those snapshots in an isolated browser page. It requires an unchanged draft. The browser reloads the saved real observation afterward.

```powershell
$env:CLIENTOPS_READ_WITH_PUBLISHER = "1"
$env:CLIENTOPS_REPLAY = "1"
node frontend/lifecycle-live.mjs
```

Omit the first variable to use the default GitHub reader alone. Omit the second to run only the live check.
