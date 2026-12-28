# ClientOps evaluation and handoff

Use the [local launch page](https://127.0.0.1:18443/launch) on the pilot machine or append `/launch` to your installation’s origin. The page and both silent WebM walkthroughs are served locally without sign-in. They show synthetic examples. The [workspace](https://127.0.0.1:18443/) requires authentication. For offline reading see the [handbook source](../clientops/launch/index.html).

## First evaluation

1. Follow [installation and recovery](self-hosting.md) from a reviewed checkout. Choose an owner and a separate reviewer. Verify the HTTPS certificate and all nine services before inviting anyone.
2. Use the bootstrap credentials privately and complete MFA. Choose New organization unless your team already gave you an invitation. Name the organization and workspace.
3. In Overview, select Company setup. Save a unique application name, then a staging service such as payments-api. To continue later, return to Company setup and choose an existing application. Changes persist at each save.
4. Create the sample incident, select Start investigation and check the reviewed release configuration diagnosis and evidence. This simulation uses no staging credentials. Review [applications](applications.md) and [telemetry](telemetry.md) before connecting actual services.
5. Run the [four sample applications](pilot-testing.md) in a separate test installation. Confirm tenant isolation and note unsupported diagnoses. Compare [capacity results](capacity.md) with your hardware.
6. In Settings, submit a rating and a specific improvement. An administrator can mark it reviewed in the feedback inbox. This is separate from [incident learning](learning.md). Product feedback stays with the operator.
7. Before adoption, rehearse a restore and an upgrade on a separate host. Have a second operator repeat these steps without developer assistance. Record the release, hardware, errors, recovery time, privacy review, reviewer and acceptance decision in the company’s own records.

## Operator reference

| Task | Reference |
| --- | --- |
| Evaluate local examples versus connected services | [Feature comparison and demos](https://127.0.0.1:18443/launch#demos) |
| Manage roles, MFA and approvals | [Workspaces](workspaces.md), [hardening](hardening.md), [approvals](approvals.md) |
| Configure external services | [Integrations](integrations.md), [notifications](notifications.md), [PR lifecycle](pr-lifecycle.md) |
| Review API operations | [OpenAPI snapshot](openapi.json), [telemetry payloads](telemetry.md), [alerts](alerts.md) |
| Troubleshoot setup and API responses | [Operator handbook](https://127.0.0.1:18443/launch#guide), [health and recovery](self-hosting.md) |
| Review storage and external data flows | [Data handling](https://127.0.0.1:18443/launch#privacy), [security](security.md) |

The OpenAPI file is a point-in-time export from the secured pilot API on migration 022. It lists registered routes and input schemas. Some responses are untyped and deployment policy can restrict access. The HTTPS proxy keeps interactive API docs private. For browser calls use the same origin and authenticated session. Never put session cookies or telemetry tokens in source code.

### Feedback API

- POST `/product-feedback` with JSON such as `{"category":"setup","rating":4,"message":"Show a staging example."}`. A workspace member receives HTTP 201 and an id. Allowed categories are setup, investigation and other. A rating is an integer from 1 through 5. Messages must be nonblank and at most 1,000 characters. Remove secrets before submission. Pattern checks cannot detect every sensitive value.
- GET `/product-feedback?offset=0` requires an administrator. Entries include id, category, rating, message, created_at and reviewed_at. Display 20 entries and use the 21st as a next-page indicator. Advance the offset by 20.
- POST `/product-feedback/{id}/review` with an empty JSON object as administrator. The first review timestamp persists across retries. Unknown or out-of-workspace ids return 404. Review status does not delete content.

The feedback table stores no author field. Audit and identity records may identify users. Assign a retention owner for database rows, logs and backups. There is no automatic feedback expiry. Keep real customer data out of the pilot and obtain permission before sharing records outside the organization.

## Repeat the release test

From a disposable loopback installation with the prerequisites in [the self-hosting guide](self-hosting.md), run `python deploy/live_test.py --launch`. This creates two test identities and workspaces, checks the landing page, plays both videos, checks mobile width, registers an app and service, resumes setup, investigates a release and tests feedback persistence and isolation. Accounts are removed during cleanup. The test leaves organization, catalog, incident and feedback records. Screenshots stay in the ignored .tools directory.
