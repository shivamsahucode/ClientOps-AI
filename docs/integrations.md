# Manage workspace connections

Sign in as an organization admin or north admin and open **Integrations**. The seeded south demo keeps its existing routes. Admin actions use the current session and the workspace ID derived from membership. All changes and test outcomes appear in the access log.

## First local check

Select **Test connection** on Prometheus, Loki and Tempo. The default local lab uses the existing Grafana reader. Tests query a constant, log labels and a small trace search respectively. A healthy result means the read endpoint responded. It does not prove your application is exporting compatible telemetry. Checks are manual and the time shown is the last saved check.

Use **Configure → Local checkout lab → Save connection** to return a telemetry provider to local data. Run a fresh workspace checkout and inspect Evidence. Disabling Tempo also removes the trace context required for Prometheus. Disabling Loki prevents the matching log and GitHub change lookup. Existing evidence remains available.

## GitHub

Enter the exact owner/repository, deployment environment and a repository-limited read token for contents and deployments. Leave the publisher blank for read-only usage. Saving replaces both tokens. The read test checks repository identity, commits and deployments. It never creates a branch or tests write access. The [draft workflow](approvals.md) requires a separate publisher token and a human decision. Only enable publishing after checking plan support and external automation costs.

## External telemetry

A trusted operator first approves exact HTTPS base URLs per workspace and provider in the server environment or ignored .env file. Replace ORG_<HEX> in [.env.example](../.env.example) with the complete uppercase tenant ID shown in Integrations. Enter comma-separated base URLs without trailing slashes, queries or credentials. Restart the API and worker for process environment changes. Only approve trusted services with controlled DNS and network access. An admin then selects an approved endpoint and enters a scoped read-only bearer token. Redirects and proxy environment variables are disabled.

The current adapters still require the lab's checkout schema, service names, trace IDs and tenant labels. Registering arbitrary applications and collecting their telemetry are separate roadmap items. Use the local lab unless you have compatible data.

## Credential lifecycle

The launcher creates CLIENTOPS_INTEGRATION_KEY locally. Keep this key private and backed up separately from database backups. Settings use AES-GCM with the tenant and provider authenticated. Losing the key prevents reading saved settings. Do not replace it during token rotation. API and worker processes share the trusted host and filesystem.

Before configuration, server defaults apply. Saving or disconnecting overrides those defaults. Disconnect removes the saved credential from the active row and prevents fallback to environment credentials. In-flight requests may finish. Revoke old tokens at the provider, remove any legacy environment secrets and protect historical backups. Reconnect with fresh credentials. Rotate by saving the full replacement configuration and retesting. No token values are returned by the management API.
