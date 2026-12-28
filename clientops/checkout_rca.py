"""Run a synthetic north checkout and forward only its trace to local ClientOps."""

import base64
import time
from getpass import getpass

import httpx

from .dbconfig import credential, setting
from .live import attributes, telemetry_get
from .telemetry import TOKEN


def extract(batches, order, trace):
    """Keep original parentage, excluding unrelated attributes and exception text."""
    groups = []
    servers = set()
    clients = set()
    timeout = False
    for batch in batches:
        resource = batch["resource"]
        service = attributes(resource)["service.name"]
        if service not in {
            "commerce-" + n for n in ("gateway", "checkout", "payment", "inventory", "shipping")
        }:
            raise ValueError("Unexpected service")
        spans = []
        for scope in batch["scopeSpans"]:
            for span in scope["spans"]:
                attrs = attributes(span)
                if base64.b64decode(span["traceId"], validate=True).hex() != trace:
                    raise ValueError("Unexpected trace")
                if span["kind"] == "SPAN_KIND_CLIENT":
                    clients.add(span["parentSpanId"])
                else:
                    if attrs.get("tenant") != "north" or attrs.get("order_id") != order:
                        raise ValueError("Unexpected order")
                    if span["kind"] == "SPAN_KIND_SERVER":
                        servers.add(span["spanId"])
                    if attrs.get("error.type") == "db.connection.timeout":
                        timeout = True
                item = {k: span[k] for k in ("startTimeUnixNano", "endTimeUnixNano")}
                for key in ("traceId", "spanId", "parentSpanId"):
                    if span.get(key):
                        item[key] = base64.b64decode(span[key], validate=True).hex()
                item["attributes"] = [
                    a
                    for a in span["attributes"]
                    if a["key"]
                    in {
                        "http.response.status_code",
                        "clientops.operation",
                        "error.type",
                        "clientops.pool_in_use",
                        "clientops.pool_limit",
                    }
                ]
                spans.append(item)
        groups.append(
            dict(
                resource=dict(
                    attributes=[
                        a
                        for a in resource["attributes"]
                        if a["key"]
                        in {
                            "service.name",
                            "clientops.previous_pool_limit",
                            "clientops.deployed_ns",
                        }
                    ]
                ),
                scopeSpans=[dict(spans=spans)],
            )
        )
    if (
        timeout
        and len(servers) == 5
        and clients <= servers
        and sum(len(g["scopeSpans"][0]["spans"]) for g in groups) == 10
    ):
        return dict(resourceSpans=groups)


def run(token):
    if (
        not TOKEN.fullmatch("Bearer " + token)
        or not token.startswith("north.")
        or ".development." not in token
    ):
        raise ValueError("Use a north development ingestion key")
    with httpx.Client(trust_env=False, timeout=20) as client:
        url = f"http://127.0.0.1:{int(setting('COMMERCE_PORT', '19000'))}"
        headers = {"Authorization": "Bearer " + credential("COMMERCE_NORTH_KEY")}
        response = client.post(url + "/checkout", headers=headers, json={"fault": "INC-009"})
        order = response.json()
        if response.status_code != 500 or order.get("error") != "payment_pool_timeout":
            raise RuntimeError("Expected the payment pool timeout")
        result = (
            client.get(url + "/orders/" + order["id"], headers=headers).raise_for_status().json()
        )
        if result["payments"]:
            raise RuntimeError("Unexpected payment")
        trace = order["trace_id"]
        for _ in range(20):
            time.sleep(1)
            reply = telemetry_get("tempo", "api/traces/" + trace, {"lab": True})
            if reply.status_code == 404:
                continue
            data = extract(reply.raise_for_status().json()["batches"], order["id"], trace)
            if data:
                client.post(
                    "http://127.0.0.1:8000/v1/traces",
                    json=data,
                    headers={"Authorization": "Bearer " + token},
                ).raise_for_status()
                return trace
        raise RuntimeError("Complete checkout trace unavailable")


if __name__ == "__main__":
    print(run(getpass("North development ingestion key: ")))
