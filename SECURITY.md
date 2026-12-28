# Reporting security concerns

Use the repository's **Security → Report a vulnerability** option if available. If that option is absent, open an issue titled “Private contact requested” without any vulnerability details and wait for a private channel. Share the affected revision, component, impact and a minimal synthetic example privately. Keep credentials, customer data, traces and raw reports out of issues and pull requests.

## Running locally

- Use disposable sample data on loopback. Keep local environment files and deployment state outside version control.
- Leave GitHub write tokens unset during evaluation. Review a proposed diff and its test evidence before approving any external action.
- Use the [static preview](README.md#preview-from-a-clone) when you only want to explore the UI. Review [security boundaries](docs/security.md) and [hardening](docs/hardening.md) before connecting a real service.
- If a credential is exposed, revoke it at the issuer, replace it locally and review access logs. Removing a file from the latest commit does not remove historical copies.
