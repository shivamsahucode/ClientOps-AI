# Send application telemetry to ClientOps

Use the secured local launcher with migration 011. Sign in as an administrator, register an application, select its environment and click **Open telemetry → Create ingestion key**. The key is shown once. Copy it into your application's secret store. The server stores only a digest. Rotation invalidates the previous key for every service in the selected environment. Revocation stops new exports without deleting existing data.

## Exporter settings

Use this in a separate PowerShell terminal at the repository root for the examples. Enter the key at the masked prompt. Do not put it in a tracked file, a URL or a screenshot.

    $secret = Read-Host 'Ingestion key' -AsSecureString
    $env:OTEL_EXPORTER_OTLP_HEADERS = 'Authorization=Bearer%20' + [System.Net.NetworkCredential]::new('', $secret).Password
    $env:OTEL_EXPORTER_OTLP_ENDPOINT = 'http://127.0.0.1:8000'
    $env:OTEL_EXPORTER_OTLP_PROTOCOL = 'http/protobuf'
    $env:OTEL_TRACES_EXPORTER = 'otlp'
    $env:OTEL_METRICS_EXPORTER = 'otlp'
    $env:OTEL_LOGS_EXPORTER = 'otlp'

The SDK appends /v1/traces, /v1/logs or /v1/metrics. Only use HTTP on trusted loopback. Remote senders need a separately secured HTTPS gateway. No public listener or cloud service is configured. Each service needs a stable service.name of up to 80 characters starting with a letter or digit and containing only letters, digits, periods, underscores and hyphens. Services are matched case-insensitively. Unknown names register automatically up to 100 services per environment. The key determines the workspace, application and environment regardless of resource attributes.

## Try a local request

Install dependencies before setting the key or in a separate terminal. The examples deliberately return HTTP 503 once, then exit. They do not require a live customer application.

### Python and FastAPI

    .\.venv\Scripts\python.exe -m venv .tools/otel17
    .\.tools\otel17\Scripts\python.exe -m pip install -r examples/telemetry/requirements.txt
    .\.tools\otel17\Scripts\python.exe examples/telemetry/fastapi_demo.py

The example connects the FastAPI instrumentor, SDK logger and metrics reader. For a long-running server initialize providers once at startup and flush on shutdown. Keep the test request outside the server.

### Node.js and Express

    npm.cmd install --prefix .tools/node17 --no-audit --no-fund express@5.3.0 @opentelemetry/api@1.10.0 @opentelemetry/auto-instrumentations-node@0.85.0
    $env:NODE_PATH = "$PWD\.tools\node17\node_modules"
    $env:OTEL_SERVICE_NAME = 'express-demo'
    $env:OTEL_NODE_RESOURCE_DETECTORS = 'env,process,host'
    node --require @opentelemetry/auto-instrumentations-node/register examples/telemetry/express_demo.cjs

For an existing app install the instrumentation packages alongside Express and preload the register module before your server entry point.

### Java and Spring Boot

Build with Java 21 and Maven. Use the OpenTelemetry Java agent JAR from Maven Central (io.opentelemetry.javaagent, opentelemetry-javaagent). Replace the agent path with your own. Attach the agent before the application JAR for an existing Spring Boot service.

    mvn -f examples/telemetry/spring/pom.xml package
    $env:OTEL_SERVICE_NAME = 'spring-demo'
    java -javaagent:.tools/java17/agent.jar -jar examples/telemetry/spring/target/telemetry-demo-1.0.jar

After testing, remove the header variable with `Remove-Item Env:OTEL_EXPORTER_OTLP_HEADERS` and revoke the demo key.

## Inspect and interpret

Use **Refresh telemetry** to see retained counts and the latest 50 records. Select **Spans**, **Logs** or **Metrics** to see the latest 50 records of a single type. Select a trace to see up to 200 associated spans and logs in the same application and environment. Refresh the application catalog to see newly discovered services. Traces flag explicit errors, exception events and HTTP 5xx responses. Logs use numeric severity. Metrics keep individual numeric values or aggregate counts and sums. These counts are observations, not unique requests. Exporter retries can duplicate records.

The receiver accepts OTLP/HTTP protobuf and JSON with optional gzip. Each batch is limited to 1 MiB before and after decompression and 1,000 observations. PostgreSQL retains the latest 5,000 observations per service across all signals. Removing a service deletes its samples. Stop exporters before removal to prevent rediscovery.

Raw log messages, stack traces, span names, URL paths, request headers, bodies and arbitrary attributes are discarded. Never encode personal data or secrets in retained fields such as service and metric names. Use trusted exporters only. The receiver is a local diagnostic store, separate from the Prometheus scrape check and the checkout-specific incident workflow. Failed spans and error logs create [alerts for triage](alerts.md). The receiver does not trigger remediation or forward samples to other providers.

## Phase 22 checkout root cause analysis

Open a trace-linked alert to see the ordered failure chain with supporting span IDs. This runs locally without an AI model, external service or additional dependencies. Run the synthetic [checkout example](../examples/checkout-rca.json) offline from the repository root with the following command.

    .\.venv\Scripts\python.exe -m unittest tests.test_checkout_rca -v

To see it in the dashboard, use a test application and the exporter settings above. This creates synthetic alerts and telemetry with a fixed trace ID.

    $headers = @{ Authorization = 'Bearer ' + [System.Net.NetworkCredential]::new('', $secret).Password }
    Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/v1/traces -Headers $headers -ContentType application/json -InFile examples/checkout-rca.json

For live data, set these OTLP attributes in your instrumentation.

- Set clientops.operation to checkout or payment on the respective spans. Export the HTTP response status on the payment span.
- Set error.type to db.connection.timeout on a failed connection acquisition. This marks the span failed. Record clientops.pool_in_use and clientops.pool_limit as positive integers for that pool at timeout.
- Supply resource attributes clientops.deployed_ns (Unix nanoseconds) and clientops.previous_pool_limit (positive integer) for the same pool when the deployment changes its limit.

The analysis requires a single failing leaf in an exact, consistent, untruncated trace. It follows consecutive failed parents. Equal usage and capacity suggest exhaustion. A lower limit deployed within the preceding hour suggests a deployment regression. This relies on exporter metadata. Check traffic and connection hold times before acting. No automatic rollback occurs.
