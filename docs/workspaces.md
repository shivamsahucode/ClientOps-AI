# Local organization setup

Use the [startup instructions](../README.md) and the local Mailpit inbox. Mailpit is shared by the whole development machine, including password reset links. Keep this demo on a trusted machine.

1. Register a new test account and verify its email. Choose **New organization**. Enter an organization name and a workspace name. Each is limited to 60 characters.
2. Select **Create organization**. The creator owns the workspace and receives administrative permissions. Each account belongs to one organization with one workspace. Accounts already assigned to a team cannot create another. Display names may repeat. The server generates an immutable workspace ID.
3. Open **Settings** to rename the organization or workspace and invite teammates. In a separate browser profile, register and verify a second account. Choose **Join team** and paste the code sent to that address. Invitations expire after 24 hours.
4. In the owner profile, choose **Refresh members**. Change the role next to the new account and confirm. The API checks access on the next request. Refresh the member dashboard to update visible controls.
5. As an investigator choose **New incident**, select the release simulation, and start the investigation. Check the timeline for a reviewed result. To exercise real telemetry, follow the live checkout steps below. No credentials or live telemetry are inherited from the seeded tenants.

| Role | Permissions |
|---|---|
| Support | View incidents and create tickets |
| Investigator | Support capabilities plus investigation and own-run cancellation |
| Reviewer | Inspect and escalate verified patches with a note |
| Approver | Review, reject, request revision, approve and retry publication |
| Auditor | Read operational data and audit logs |
| Admin | Investigate, manage the team, edit workspace settings and read audit data |
| Disabled | No dashboard or incident access until an admin restores a role |

Members start in support. Admins cannot change their own role or the owner's role. The owner remains an admin. Role changes record the acting subject, target member ID and old and new roles in the access log. Disable an account to preserve its history. An already running activity can finish before the next authorization check.

Seeded north and south accounts keep their original Keycloak and database permissions. Settings manages invited accounts, including those who joined before migration 007. Previously accepted invitations only stored email hashes, so older entries display a member ID. Demo administrators, reviewers and approvers remain separately provisioned. South remains outside the remediation workflow.

## Live workspace checkout

1. Sign in as an admin, investigator or support member. Choose **New incident → Live workspace checkout** and describe the customer issue. Choose **Invalid shipping quote** for a first run.
2. Create the incident. ClientOps calls the local checkout lab with a workspace-scoped credential, places one synthetic order and saves the returned trace ID. The lab simulates payment records locally. There is no payment provider. The API accepts POST /incidents/checkout with only a ticket and fault (INC-001 through INC-006). Workspace members cannot supply the tenant or a trace ID.
3. Allow about 10 seconds for export. An admin or investigator can click **Start investigation**. Open **Evidence** and look for a Tempo trace, Loki checkout events and a Prometheus count. The count is cumulative. A matching error in both the trace and log supports the diagnosis. Loki checks the last hour. See [telemetry boundaries](live.md#evidence-boundaries) for shared viewer limitations.
4. If the lab is offline, restart it with the launcher. A failed incident save may leave a synthetic order in the lab. Resubmitting creates a new order.

### Workspace remediation

1. Configure [GitHub history](#optional-github-history) for this workspace. The shared commerce image needs the exact commit SHA from a [Git-linked build](github.md#identify-a-build). Use the matching private repository and ensure its main commit is available locally. The sandbox accepts only the reviewed workspace-compatible commerce/app.py version. Other applications and unlinked builds cannot generate patches.
2. In Settings assign a teammate the approver role. An optional reviewer can escalate with a note. Admins and investigators can request remediation. Neither the investigation initiator nor the patch requester may approve their own work after switching roles.
3. Create a fresh live workspace checkout with **Invalid shipping quote** or **Duplicate synthetic charge**. Run the investigation and confirm GitHub code, Tempo and Loki evidence. Select **Generate & verify patch**. Inspect Tests and Code diff. Verification runs on synthetic data in network-isolated Docker containers.
4. In a separate account open **Approvals** and check the repository, base revision, patch digest, control tests and risk. Approving immediately attempts to create a branch and draft. The decision persists if publication fails. Use Retry only after inspecting the failure and the remote state. No merge or deployment is performed.
5. For local-only use leave `CLIENTOPS_ORG_<HEX>_GITHUB_PR_TOKEN` unset. For authorized publishing use a separate publisher token following the [review guide](approvals.md#enable-publication). Confirm private draft support and disable any paid workflows or external automation first. Generated commits include [skip ci], which cannot prevent every third-party trigger. If private drafts are unavailable on your free plan, leave publishing disabled.

### Optional GitHub history

Prefer [Integrations](integrations.md) for dashboard-managed settings. Before the first save or disconnect, the local server operator can configure a separate repository for each organization. Open **Integrations**, copy the org_ identifier, uppercase the full identifier and substitute it for `ORG_<HEX>` in the REPO, ENVIRONMENT and TOKEN entries in [.env.example](../.env.example). Add the uncommented settings only to the ignored .env file. Use a repository-specific token with read access to contents and deployments. Restart the worker after changing credentials. Do not reuse north credentials. Leave all three unset for local-only investigations.

History is sampled at checkout time. File evidence requires a matching COMMERCE_GIT_SHA from the shared lab image in the configured repository. Deployment timing alone cannot prove which revision caused a failure. Check Evidence for unavailable or missing configuration messages. No GitHub write access is needed.

## Isolation and upgrades

The API resolves membership by the verified Keycloak subject. Workspace IDs use an org_ prefix followed by a server-generated UUID. The new clientops_workspace database login has no bypass privileges. PostgreSQL row policies use a transaction-local tenant setting. A separate subject-scoped lookup locates the caller's membership. The application is trusted to set that scope. This shared login must stay private. North and south retain dedicated database roles.

For manual deployment, run python -m clientops.dbconfig before Alembic, preserve the generated CLIENTOPS_WORKSPACE_PASSWORD in the ignored .env, and run python -m alembic upgrade head. Restart the API, worker and OPA and rebuild the frontend. Migration 007 refuses downgrade while custom organizations exist. Back up the database before planning a rollback.
