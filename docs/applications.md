# Applications and services

Open **Applications** in the dashboard. Workspace and north admins can manage the catalog and check health. Other members with read access can view it. All edits and checks are recorded in the audit log.

## Register a deployment

1. Choose **Register application**, enter a name such as Store and save it. Names are unique within a workspace, ignoring case.
2. Select **development**, **staging** or **production**. Each environment has its own service list. Register billing first, then checkout so you can link checkout to billing.
3. Choose **Add service**. Use a stable name such as checkout-api. Service names are unique within an application and environment. You can register the same name in another environment.
4. Enter up to 20 GitHub owner/repository names separated by commas or whitespace. These links document the relevant codebases. They do not clone code, grant access, change the GitHub connection or authorize publication.
5. Select the monitoring sources for this deployment. Manage actual connections in [Integrations](integrations.md). Prometheus powers the manual health check. Loki and Tempo associations describe where the service sends logs and traces. Application instrumentation and automatic discovery are future work.
6. Select direct dependencies in the same application and environment. Each service card shows its dependencies and their last recorded health. Use **Edit service** to change links. Remove incoming links before removing a service. Remove all deployments before removing an application. Removing catalog records leaves GitHub repositories and running software untouched.

## Check health

An admin can click **Check health** for the selected environment. ClientOps reads the existing workspace Prometheus connection once and takes the minimum up value across matching scrape targets for each service. Configure these target labels in your own Prometheus setup.

| Label | Value |
|---|---|
| tenant | Exact workspace ID shown in Integrations |
| application | Application UUID shown in Applications |
| environment | development, staging or production |
| service | Exact service name, including capitalization |

A failed scrape marks the service down. A successful scrape only confirms the monitored target responded. It cannot establish that user requests succeed. An unavailable query, missing labels, an unchecked service or a check older than five minutes prevents an all-up result. A single down service marks the environment down. Otherwise every registered service must be up for the environment to show up. The dashboard refreshes stored results when polling is enabled. A fresh probe requires **Check health**.

The bundled checkout lab does not automatically generate these labels for newly registered applications. Expect unknown until matching data exists. Catalog registration alone does not redirect existing checkout incidents, investigation agents or draft PRs.
