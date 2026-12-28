# Phase 4 checkout lab

This local application generates orders for investigation. It has no connection to a real payment processor. Use synthetic inputs only. Use the trace ID to [investigate live evidence](live.md) in ClientOps.

## Start and stop

Run in PowerShell at the repository root with Docker Desktop and the project's Python 3.12 environment. The shared image has one process per container. Build the gateway image before starting the stack, including after source changes.

    .\.venv\Scripts\python.exe -m clientops.dbconfig
    docker compose -f compose.commerce.yaml build gateway
    docker compose -f compose.commerce.yaml up -d --wait
    docker compose -f compose.commerce.yaml ps

Use [the console](http://127.0.0.1:19000/) with COMMERCE_NORTH_KEY or COMMERCE_SOUTH_KEY from .env. The console sends the key only to the local gateway. The API is documented at http://127.0.0.1:19000/docs. Use a Bearer header with the same key. Leave the tenant out of the request body.

    $key = .\.venv\Scripts\python.exe -c "from clientops.dbconfig import credential; print(credential('COMMERCE_NORTH_KEY'))"
    $headers = @{ Authorization = "Bearer $key" }
    $order = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:19000/checkout -Headers $headers -ContentType application/json -Body '{"sku":"mug","quantity":1,"version":"v18","fault":"none"}'
    Invoke-RestMethod -Uri "http://127.0.0.1:19000/orders/$($order.id)" -Headers $headers

A healthy checkout returns 201. Injected failures return non-2xx responses containing the order ID and trace ID. The console reads the order even on failure. Supplying a previously used order UUID for the same tenant returns 409 before another charge is attempted. Amounts are INR minor units. The inventory service checks stock without reserving or decrementing it.

## Reproduce incidents

Faults apply only to the submitted request. The healthy control is always available. Use the same tenant, SKU and quantity when comparing versions.

| Scenario | Observation | Comparison |
| --- | --- | --- |
| INC-001 | 500 and missing CHECKOUT_REGION before downstream calls | v17 succeeds, v18 fails |
| INC-002 | 504 while waiting 200 ms for a 700 ms shipping request | Both versions time out. The downstream service may finish later |
| INC-003 | 503 when a second connection cannot be checked out of a one-slot PostgreSQL pool | The pool exists only for that order |
| INC-004 | 409 when express checkout is enabled without a carrier | Only v18 enables the flag |
| INC-005 | 409 and two simulated charges | First write commits, acknowledgement fails and retry uses a different payment key |
| INC-006 | 502 and the unexpected shipping_fee field | Healthy quotes use cents |
| INC-007 | 403 for disabled merchant shipping | North fails, south succeeds |
| INC-008 | 500, missing service events and missing checkout server span | Gateway trace and aggregate metrics remain. Do not infer a root cause |

## Inspect evidence

The gateway calls checkout, which calls inventory, shipping and payment over HTTP. All five services propagate W3C trace context and export OpenTelemetry signals. PostgreSQL stores orders, payments, inventory and a timestamped event timeline. Each order carries a source fingerprint derived from the Python files. The v17 and v18 settings are selectable release profiles within one build. This demo does not create Git history or deploy two separate binaries.

Open [Grafana](http://127.0.0.1:13000/d/commerce-lab) as admin with COMMERCE_GRAFANA_PASSWORD from .env. Allow several seconds for ingestion. The dashboard shows cumulative request counts and mean latency since each service started. In Explore, select Tempo and paste the trace ID. For Loki use the following query with your ID.

    {service_name=~"commerce-.+"} |= "TRACE_ID"

For Prometheus, compare failures by version and tenant.

    sum by (tenant, version, status) (commerce_requests_total{component="gateway",status=~"[45].."})

The demo has separate API keys from ClientOps. Tenant scoping is enforced by the gateway. The private service network, shared application database role and Grafana administrator are trusted across tenants. Keep the stack on loopback. Do not give the Grafana admin password to agents. The named PostgreSQL volume persists across restarts. The all-in-one telemetry container is disposable and may lose history on recreation.

## Verification

With the commerce stack running, run only its integration tests or include them in the isolated ClientOps verification. The tests add synthetic orders to the running commerce database.

    .\.venv\Scripts\python.exe -m clientops.setup_viewer
    $env:CLIENTOPS_TEST_COMMERCE = "1"
    .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_commerce.py -v
    .\.venv\Scripts\python.exe scripts\verify_compose.py

Stop the commerce stack independently with the following command.

    docker compose -f compose.commerce.yaml down

## Phase 22 live checkout investigation

With ClientOps running, run the following from the repository root using the existing Chrome and Playwright installation.

    node frontend/checkout-live.mjs

This signs in to local Keycloak as north-admin, creates a separate development application, runs INC-009, verifies the rendered chain in Chrome, prints the case URL and saves a screenshot in .tools/checkout-rca.png. It revokes its ingestion key afterwards. The synthetic order, application and alerts remain for inspection.

For a repeat run against your own north development application, create a development ingestion key and enter it at the prompt.

    .\.venv\Scripts\python.exe -m clientops.checkout_rca

Open **Alerts** and select the commerce-checkout HTTP 500 for the printed trace. The command initiates a new order and imports only that order's local Tempo trace. The standalone commerce console sends to Tempo only.

INC-009 on v18 holds the only connection in a request-local payment pool and waits 100 ms for another. The timeout is real. The prior limit of four is simulated and the payment process startup time represents deployment. After one hour the expected finding becomes pool exhaustion alone. To repeat the recent deployment test after that interval, restart the local payment service when idle with `docker compose -f compose.commerce.yaml restart payment`. The v17 control bypasses the fault. No external payment service is involved.

### Repeat the complete Phase 22 browser check

Prepare the Python environment from [the telemetry guide](telemetry.md) at .tools/otel17 or set OTEL_PYTHON to the interpreter with examples/telemetry/requirements.txt installed. Start ClientOps and run within one hour of payment startup.

    node frontend/checkout-live.mjs --full

The full check also runs a separate local FastAPI report endpoint through TestClient and exports its healthy and failed requests and error log to the running API. The test submits a support report, sample CPU and database gauge readings and locally signed GitHub deployment events. Chrome verifies correlation with a matching revision, then checks that a conflicting revision removes the release hypothesis. No request goes to GitHub. This leaves local test cases and revokes both temporary keys. The screenshot .tools/report-evidence.png captures the matching revision before the conflict.
