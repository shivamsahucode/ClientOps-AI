"""One real instrumented ASGI request. Run in a separate demo virtual environment."""

import os

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import SimpleLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

if not os.getenv("OTEL_EXPORTER_OTLP_HEADERS"):
    raise SystemExit("Set the OTLP environment variables first.")

resource = Resource.create({"service.name": "fastapi-demo"})
traces = TracerProvider(resource=resource)
traces.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter()))
logs = LoggerProvider(resource=resource)
logs.add_log_record_processor(SimpleLogRecordProcessor(OTLPLogExporter()))
logger = logs.get_logger("demo")
metrics = MeterProvider(
    resource=resource, metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())]
)
counter = metrics.get_meter("demo").create_counter("checkout.failures")
app = FastAPI()


@app.get("/checkout")
def checkout():
    counter.add(1)
    logger.emit(severity_number=SeverityNumber.ERROR, body="Synthetic checkout error")
    raise HTTPException(503, "Synthetic checkout error")


FastAPIInstrumentor.instrument_app(app, tracer_provider=traces, meter_provider=metrics)
with TestClient(app) as client:
    assert client.get("/checkout").status_code == 503
metrics.shutdown()
logs.shutdown()
traces.shutdown()
