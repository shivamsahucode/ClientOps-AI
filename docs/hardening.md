# Phase 29 operator guide

This is a local pilot implementation. Keep the stack on loopback. The [security architecture](security.md) describes the trusted host, cleartext development endpoints and separate services.

## Identity and monitoring

Open [Settings](http://127.0.0.1:8000/#settings) to pair a Keycloak authenticator, view active ClientOps sessions and end other dashboard sessions for the same subject. The dashboard stores tokens server-side, checks expiration and limits session inactivity to 15 minutes. Background requests can keep a session active until token expiry. Ending a ClientOps session does not revoke Keycloak SSO or independent bearer tokens. Revoke those through the identity provider.

Set CLIENTOPS_REQUIRE_OTP=1 in the launcher process environment before account setup to enable CONFIGURE_TOTP as a default required action for new Keycloak registrations. The setting persists in the realm. Removing the variable leaves the realm unchanged. Existing users must enroll separately. Confirm coverage and recovery procedures before opening a pilot. Registration policy testing used a mock to preserve the shared development realm.

Admins and auditors see tenant-specific denials and policy outages for the last day, delivery failures, encrypted integration count and aged telemetry samples. Review [Audit logs](http://127.0.0.1:8000/#audit) for policy decisions. This panel does not aggregate Keycloak authentication failures or send alerts. Monitor Keycloak and host logs separately.

The secured API uses rolling one-minute limits per connecting IP per process. Login and recovery share 30 requests, other GET requests share 1,200 and other methods share 240. Static assets are excluded. HTTP 429 includes Retry-After. A shared proxy would share the same budget. Use deployment-level limits and tested proxy configuration before scaling.

New ticket and alert text is filtered for common credential formats. API validation errors omit rejected input values. Knowledge ingestion and generation check for common embedded instructions and secret patterns, including in generated answers. These checks are heuristic. They do not sanitize historical records or guarantee safe model outputs. Continue to require human review. The two Docker execution paths disable IPC, core dumps and privileged capabilities and limit file descriptors alongside existing network, memory, CPU and process limits.

## Offline operations

Run from the repository root using the project virtual environment. Restrict owner credentials and these commands to authorized operators. Stop traffic and workers before maintenance. Leave the database running. Protect operator logs separately. Never put keys on the command line or commit credentials or archives.

- **Backup** uses a fresh independent 32-byte URL-safe base64 key stored separately as CLIENTOPS_BACKUP_KEY_FILE. Run `python -m clientops.maintenance backup --archive <new-external-path>`. The destination must be outside the repository and must not exist. Use an access-controlled location. The archive contains the application PostgreSQL database only. Keep separate backups of Keycloak, Temporal, external storage and integration keys.
- **Recovery** uses `python -m clientops.maintenance recover --archive <trusted-external-path>`. The tool authenticates the archive and restores to a new, uniquely named local database in the existing cluster using the existing roles. Verify records and privileges before planning any cutover. Never restore untrusted dumps. This tool does not switch traffic or replace the active database. See [PostgreSQL restore options](https://www.postgresql.org/docs/current/app-pgrestore.html).
- **Practice** with `python -m clientops.maintenance drill`. This uses an ephemeral in-memory key and removes only its generated scratch database. Backup and recovery currently buffer the dump in memory. Validate capacity for larger installations.
- **Encryption key rotation** requires a tested backup, access to the current integration key and a new independent 32-byte key provided through CLIENTOPS_INTEGRATION_KEY_NEXT_FILE. Run `python -m clientops.maintenance rotate` to verify and roll back. To commit while offline append `--confirm rotate`. Switch CLIENTOPS_INTEGRATION_KEY_FILE to the new key before restarting all readers. Keep prior keys protected for backup recovery. Rotate provider credentials separately through [Integrations](integrations.md).
- **Retention** uses `python -m clientops.maintenance retain` to preview all workspaces. Defaults are 30 days for telemetry and delivered notifications, seven days past expiry for unaccepted invitations and 365 days for access decisions. Review applicable retention requirements and holds before appending `--confirm retain`. This is operator-run. Incident history, learning records, undelivered queue items and archives have separate lifecycles.
- **Remove app membership** with `python -m clientops.maintenance delete-account --tenant <org_id> --subject <subject>`. Preview first. To commit append `--confirm delete-account:<org_id>:<subject>`. This removes the managed membership, related invitations, delegations and read state and pseudonymizes the user link. Owners are protected. Historical references and audit records can still identify the former user. Revoke access and delete the identity separately in Keycloak.
- **Delete workspace** with `python -m clientops.maintenance delete-org --tenant <org_id>`. The tool checks tenant table coverage, rejects demo tenants and requires a workspace owner. To commit append `--confirm delete-org:<org_id>` only after authorization. This affects app database records. Separately handle external identities, jobs, archives and provider data. Neither command constitutes a complete privacy erasure workflow.

## Acceptance tests

Run `node frontend/security-live.mjs` on the local demo. It creates a synthetic redaction incident and skips revocation if other sessions already exist. With the repository root on PYTHONPATH, run `python tests/security_mfa.py` to create and remove a disposable local realm identity and test a fresh two-factor login. Run `python tests/security_recovery.py` to restore a temporary copy, test re-encryption, retention and isolated deletion, then remove the copy.

Before any company pilot, require independent security review, deployment-specific TLS and network isolation, identity recovery and MFA enforcement verification, reviewed retention and erasure policies, monitored audit storage and an end-to-end recovery plan for all services.
