"""Bounded read-only queries for one tenant and one checkout trace."""

import base64
import json
import os
import re

import httpx

from .decision import FAILURES
from .evidence import Evidence


def attributes(record):
    return {a["key"]: next(iter(a["value"].values())) for a in record.get("attributes", [])}


def logs(client, tenant, trace, row):
    if disabled("loki"):
        return []
    query = '{service_name="commerce-checkout"} |= "' + trace + '" | json | tenant="' + tenant + '"'
    streams = (
        client.get(
            "loki/loki/api/v1/query_range", params={"query": query, "limit": 40, "since": "1h"}
        )
        .raise_for_status()
        .json()["data"]["result"]
    )
    rows = []
    build = None
    for stream in streams:
        for timestamp, line in stream["values"]:
            event = json.loads(line)
            if (event.get("tenant"), event.get("trace_id"), event.get("service")) != (
                tenant,
                trace,
                "checkout",
            ):
                continue
            if (
                event["event"] == "release_config"
                and re.fullmatch("[0-9a-f]{16}", event["revision"])
                and event["version"] in ("v17", "v18")
            ):
                build = (timestamp, event.get("git_sha"))
                state = "missing" if event.get("region") == "missing" else "configured"
                rows.append(
                    row(
                        "config",
                        f"Loki · {event['version']} build {event['revision']} · region {state}, express checkout {event.get('express_checkout') is True}",
                    )
                )
            if event["event"] == "error" and event.get("reason") in FAILURES:
                reason = event["reason"]
                rows.append(row("log_" + reason, f"Loki · checkout error {reason}"))
    if build:
        from .github import context

        rows.extend(context(tenant, *build, row))
    return rows


def observations(client, tenant, trace, row):
    if disabled("tempo"):
        return []
    response = client.get("tempo/api/traces/" + trace)
    if response.status_code == 404:
        return []
    spans = {}
    for batch in response.raise_for_status().json()["batches"]:
        service = attributes(batch["resource"]).get("service.name")
        for scope in batch["scopeSpans"]:
            for span in scope["spans"]:
                if span["kind"] != "SPAN_KIND_SERVER":
                    continue
                attrs = attributes(span)
                name = span["name"]
                if (
                    attrs.get("tenant") != tenant
                    or service != "commerce-" + name
                    or base64.b64decode(span["traceId"], validate=True).hex() != trace
                    or name not in {"gateway", "checkout", "inventory", "payment", "shipping"}
                ):
                    return []
                spans[name] = span
    if "gateway" not in spans:
        return []
    gateway = attributes(spans["gateway"])
    version = gateway["version"]
    status = str(gateway["http.response.status_code"])
    if version not in {"v17", "v18"} or not re.fullmatch("[1-5][0-9]{2}", status):
        return []
    if any(
        attributes(s).get("order_id") != gateway["order_id"]
        or attributes(s).get("version") != version
        for s in spans.values()
    ):
        return []
    rows = [row("trace", f"Tempo · {version} HTTP {status} · services {', '.join(sorted(spans))}")]
    checkout = spans.get("checkout")
    if (
        checkout
        and int(status) >= 400
        and str(attributes(checkout)["http.response.status_code"]) == status
    ):
        for event in checkout.get("events", []):
            reason = attributes(event).get("reason")
            if event["name"] == "error" and reason in FAILURES:
                rows.append(row("span_" + reason, f"Tempo · checkout span failed with {reason}"))
    query = (
        'sum(commerce_requests_total{component="gateway",tenant="'
        + tenant
        + '",version="'
        + version
        + '",status="'
        + status
        + '"})'
    )
    if disabled("prometheus"):
        return rows
    series = (
        client.get("prometheus/api/v1/query", params={"query": query})
        .raise_for_status()
        .json()["data"]["result"]
    )
    if series:
        timestamp, value = series[0]["value"]
        rows.append(
            row(
                "metric",
                f"Prometheus · {tenant} {version} HTTP {status} · cumulative gateway count {int(float(value))} at Unix time {int(timestamp)}",
            )
        )
    return rows


def telemetry_get(provider, path, config, **kwargs):
    if config.get("lab"):
        from .dbconfig import credential, setting

        port = int(setting("COMMERCE_GRAFANA_PORT", "13000"))
        url = f"http://127.0.0.1:{port}/api/datasources/proxy/uid/{provider}/{path}"
        auth = ("clientops-reader", credential("CLIENTOPS_VIEWER_PASSWORD"))
        headers = {"Accept": "application/json"}
    else:
        url = config["endpoint"] + "/" + path
        auth = None
        headers = {"Accept": "application/json", "Authorization": "Bearer " + config["token"]}
    return httpx.get(
        url,
        auth=auth,
        headers=headers,
        timeout=3,
        trust_env=False,
        follow_redirects=False,
        **kwargs,
    )


def disabled(provider):
    return json.loads(os.getenv("CLIENTOPS_ROUTES", "{}")).get(provider, {}).get("disabled", False)


class Telemetry:
    def get(self, target, **kwargs):
        provider, path = target.split("/", 1)
        config = json.loads(os.getenv("CLIENTOPS_ROUTES", "{}")).get(provider, {"lab": True})
        return telemetry_get(provider, path, config, **kwargs)


def collect(tenant, trace, source):
    if (
        not re.fullmatch(r"north|south|org_[0-9a-f]{32}", tenant)
        or source not in {"obs", "deploy"}
        or not re.fullmatch("[0-9a-f]{32}", trace)
    ):
        raise PermissionError("Invalid telemetry scope")

    def row(signal, detail):
        return Evidence(f"{tenant}:{source}:{trace}:{signal[:30]}", source, signal, detail)

    try:
        return (observations if source == "obs" else logs)(Telemetry(), tenant, trace, row)
    except (httpx.HTTPError, KeyError, TypeError, ValueError, IndexError):
        raise RuntimeError("Telemetry query failed") from None
