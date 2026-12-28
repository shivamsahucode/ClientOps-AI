# ClientOps local security model

Use synthetic cases only. PostgreSQL mode and Temporal mode both require Keycloak and OPA. The standalone SQLite demo uses different local data and temporary development tokens.

## Local identities

The clientops realm imports on first startup. The clientops-console public client has only the authorization-code flow with S256 PKCE. Use http://127.0.0.1:8000/ for browser login. The generated passwords live in the ignored .env file. Each account's variable is KC_ followed by its uppercase username with underscores replacing hyphens.

| Account | Scope |
| --- | --- |
| north-investigator | Read, create, investigate and cancel its own running jobs |
| south-investigator | Same permissions in south |
| north-support | Read and create |
| north-reviewer | Inspect and escalate verified patches |
| north-approver | Inspect, escalate, approve, reject, request revision and retry approved drafts |
| north-auditor | Read incidents and patch reviews |
| north-admin | Manage north incidents, run remediation and inspect reviews. Approval requires the approver role. |

See [draft authorization](approvals.md) for publication credentials and review boundaries. The Keycloak bootstrap administrator is separate from the application admin. Sign into http://127.0.0.1:18080/admin/ as clientops-admin with KC_ADMIN_PASSWORD for local realm maintenance. The imported users have fixed subject IDs matched in migration 003. A new user needs one tenant group, corresponding realm roles and provisioned users and memberships rows. Matching a username alone grants nothing.

## Enforcement

- The API validates the JWT against the configured realm JWKS, issuer, RS256 algorithm, expiration, audience, client and tenant group. Use a Bearer access token for direct API requests. The console uses state, nonce and PKCE with a server-side code exchange. The browser gets an opaque HttpOnly session cookie. Mutating cookie requests require the registered origin. Restarting the API clears sessions.
- Only roles present in both Keycloak and the selected tenant's PostgreSQL memberships reach OPA. Tenant selection comes from the verified token. PostgreSQL RLS limits resource lookup. Cross-tenant case IDs return 404. Cancellation checks the initiating subject against the delegation or requires tenant admin. The API returns 403 for policy denial and 503 if the policy service is unavailable. No permission is cached across requests.
- API decisions on authenticated resources and agent authorization outcomes are recorded in access_log. The application cannot edit or delete these records. Failed authentication and case lookups rejected before OPA do not create decision rows.
- Temporal uses queue clientops-investigations-v2. Finish old v1 jobs with the matching Phase 2 worker before upgrading. A delegation ID, tenant and case travel in workflow history. The grant binds to one run for 30 minutes. Each agent call checks the current database membership, active case, scenario, role and allowed operation. Revoking a database membership affects subsequent calls. A Keycloak role change alone does not immediately invalidate issued tokens or grants.
- Diagnostics reads observability fixtures and changes reads deployment fixtures. Critic and communication can only review and draft. The worker signs each A2A body with a per-agent in-memory Ed25519 key. The recipient checks audience, expiry, body digest, request ID reuse and tenant for evidence requests. Agent processes receive public verification keys. A worker restart generates new keys. No Keycloak token or private signing key is passed to MCP.
- OPA policy files are mounted read-only. Its API accepts decision requests and health checks. Recreate the OPA service after policy edits. Test policy changes with the isolated verification script.

## Credentials and deployment limits

Run python -m clientops.dbconfig to generate missing local secrets. Existing values are preserved. Keycloak imports credentials at initial realm creation. Changing .env does not rotate accounts already stored in Keycloak or database volumes. Rotate them at the backing service and update the matching local settings. Python database connections also support POSTGRES_PASSWORD_FILE and CLIENTOPS_NORTH_PASSWORD_FILE or CLIENTOPS_SOUTH_PASSWORD_FILE. Explicit files take precedence and missing files cause an error. Restart connection pools after rotating database credentials.

This is a trusted-host development setup. Compose uses plaintext local bootstrap settings, development HTTP, and a private PostgreSQL volume for Keycloak. Keep .env, Docker inspection output and database backups private. The host OS account can read project files. Temporal's gRPC port has no independent authentication. Do not expose these services publicly. External secret management, TLS, centralized session revocation, identity provisioning and production service isolation remain deployment work.
