"""Independent synthetic report service for the Phase 22 live browser test."""

import sys
from time import time_ns

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import SimpleLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

headers = {"Authorization": "Bearer " + sys.stdin.readline().strip()}
base = "http://127.0.0.1:8000/v1/"
resource = Resource.create({"service.name": "report-worker", "vcs.ref.head.revision": "a" * 40})
provider = TracerProvider(resource=resource)
provider.add_span_processor(
    SimpleSpanProcessor(OTLPSpanExporter(endpoint=base + "traces", headers=headers))
)
logs = LoggerProvider(resource=resource)
logs.add_log_record_processor(
    SimpleLogRecordProcessor(OTLPLogExporter(endpoint=base + "logs", headers=headers))
)
app = FastAPI()


@app.get("/reports")
def report(fail: bool):
    with provider.get_tracer("reports").start_as_current_span("render") as span:
        code = 503 if fail else 200
        span.set_attribute("http.response.status_code", code)
        if fail:
            logs.get_logger("reports").emit(
                timestamp=time_ns(), severity_number=SeverityNumber.ERROR, body="Render unavailable"
            )
        return Response(format(span.get_span_context().trace_id, "032x"), status_code=code)


with TestClient(app) as client:
    assert client.get("/reports?fail=false").status_code == 200
    result = client.get("/reports?fail=true")
    assert result.status_code == 503
    print(result.text)
provider.shutdown()
logs.shutdown()
