"""Exercise INC-009 on a disposable internal commerce network with no published ports."""

import base64
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

ROOT = Path(__file__).resolve().parents[1]
ORDER = """
import os,httpx
r=httpx.post("http://127.0.0.1:8080/checkout",json={"fault":"INC-009"},
 headers={"Authorization":"Bearer "+os.environ["NORTH_KEY"]},timeout=25)
assert r.status_code==500, r.status_code
print(r.json()["trace_id"])
"""
READ = """
import base64,pathlib
for p in pathlib.Path('/tmp').glob('*.pb'):
 print(base64.b64encode(p.read_bytes()).decode())
"""


def main():
    env = os.environ.copy()
    for key in [
        "PG_PASSWORD",
        "PG_OWNER",
        "WORKSPACE_KEY",
        "NORTH_KEY",
        "SOUTH_KEY",
        "GRAFANA_PASSWORD",
    ]:
        env["COMMERCE_" + key] = secrets.token_hex(24)
    project = "checkout-pilot-" + uuid4().hex[:12]

    def compose(*args):
        return subprocess.check_output(
            [
                "docker",
                "compose",
                "-p",
                project,
                "-f",
                "compose.commerce.yaml",
                "-f",
                "deploy/pilot-commerce.yaml",
                *args,
            ],
            env=env,
            cwd=ROOT,
            text=True,
        ).strip()

    try:
        compose("up", "--no-build", "-d", "--wait", "--wait-timeout", "150")
        trace = compose("exec", "-T", "gateway", "python", "-c", ORDER)
        for _ in range(10):
            time.sleep(1)
            batch = ExportTraceServiceRequest()
            for payload in compose("exec", "-T", "telemetry", "python", "-c", READ).splitlines():
                batch.MergeFromString(base64.b64decode(payload))
            spans = [
                s for r in batch.resource_spans for scope in r.scope_spans for s in scope.spans
            ]
            if {"payment", "checkout", "gateway"} <= {
                s.name for s in spans if s.trace_id.hex() == trace
            }:
                break
        else:
            raise RuntimeError("Missing checkout spans")
        assert all(s.trace_id.hex() == trace for s in spans)
        report = dict(
            name="commerce-payment",
            trace=trace,
            protobuf=base64.b64encode(batch.SerializeToString()).decode(),
        )
    finally:
        compose("down", "--volumes")
    directory = ROOT / ".tools" / project
    directory.mkdir(parents=True)
    evidence = directory / "checkout.json"
    evidence.write_text(json.dumps([report]))
    subprocess.run(
        [sys.executable, "deploy/live_test.py", "--observations", str(evidence)],
        cwd=ROOT,
        check=True,
    )


if __name__ == "__main__":
    main()
