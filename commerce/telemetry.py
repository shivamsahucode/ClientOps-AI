"""OTLP signals with the same identifiers as the order's local evidence."""

import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter, time_ns

import psycopg
from opentelemetry import propagate, trace
from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from psycopg.types.json import Jsonb

SERVICE = os.environ["SERVICE"]
REVISION = hashlib.sha256(
    b"".join(p.read_bytes() for p in sorted(Path("/app").glob("*.py")))
).hexdigest()[:16]
metadata = {"service.name": "commerce-" + SERVICE, "service.version": REVISION}
if SERVICE == "payment":
    metadata.update({"clientops.previous_pool_limit": 4, "clientops.deployed_ns": time_ns()})
resource = Resource.create(metadata)
provider = TracerProvider(resource=resource)
provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
tracer = provider.get_tracer("commerce")
logs = LoggerProvider(resource=resource)
logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
logger = logs.get_logger("commerce")
meter_provider = MeterProvider(
    resource=resource, metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())]
)
meter = meter_provider.get_meter("commerce")
requests = meter.create_counter("commerce_requests")
duration = meter.create_histogram("commerce_duration", unit="s")


def ids():
    ctx = trace.get_current_span().get_span_context()
    return {"trace_id": format(ctx.trace_id, "032x"), "span_id": format(ctx.span_id, "016x")}


@contextmanager
def operation(order, headers=None):
    start = perf_counter()
    # Never trust a public client's trace or baggage headers.
    parent = (
        propagate.extract({"traceparent": headers.get("traceparent", "")}) if headers else Context()
    )
    labels = {"tenant": order.tenant, "version": order.version, "component": SERVICE}
    attributes = {**labels, "order_id": str(order.id)}
    if SERVICE in ("checkout", "payment"):
        attributes["clientops.operation"] = SERVICE
    source = trace.NoOpTracer() if order.fault == "INC-008" and SERVICE != "gateway" else tracer
    with source.start_as_current_span(
        SERVICE, context=parent, kind=trace.SpanKind.SERVER, attributes=attributes
    ) as span:
        result = {"status": 500}
        try:
            yield result
        finally:
            status = result["status"]
            took = perf_counter() - start
            span.set_attribute("http.response.status_code", status)
            if status >= 400:
                span.set_status(trace.StatusCode.ERROR)
            labels["status"] = str(status)
            requests.add(1, labels)
            duration.record(took, labels)


def emit(order, event, **attributes):
    if order.fault == "INC-008":
        return
    fields = {
        **ids(),
        "service": SERVICE,
        "tenant": order.tenant,
        "order_id": str(order.id),
        "version": order.version,
        "revision": REVISION,
        "git_sha": os.getenv("COMMERCE_GIT_SHA", ""),
        "event": event,
        **attributes,
    }
    print(json.dumps(fields), flush=True)
    logger.emit(body=json.dumps(fields), severity_text="INFO", severity_number=SeverityNumber.INFO)
    trace.get_current_span().add_event(event, attributes)
    with psycopg.connect() as db:
        db.execute(
            """INSERT INTO events(tenant,order_id,service,trace_id,span_id,event,attributes)
           VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (
                order.tenant,
                order.id,
                SERVICE,
                fields["trace_id"],
                fields["span_id"],
                event,
                Jsonb(attributes),
            ),
        )
