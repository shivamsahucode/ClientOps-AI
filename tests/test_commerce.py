"""Black-box tests against the local commerce Compose stack."""

import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx

from clientops.dbconfig import credential, setting


@unittest.skipUnless(os.getenv("CLIENTOPS_TEST_COMMERCE") == "1", "requires commerce Compose stack")
class Commerce(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.url = "http://127.0.0.1:" + setting("COMMERCE_PORT", "19000")
        cls.clients = {}
        for tenant in ("north", "south"):
            key = credential("COMMERCE_" + tenant.upper() + "_KEY")
            cls.clients[tenant] = cls.enterClassContext(
                httpx.Client(
                    base_url=cls.url,
                    headers={"Authorization": "Bearer " + key},
                    timeout=25,
                    trust_env=False,
                )
            )

    def order(self, fault="none", tenant="north", version="v18", expected=201, **kwargs):
        api = self.clients[tenant]
        response = api.post("/checkout", json=dict(fault=fault, version=version, **kwargs))
        self.assertEqual(response.status_code, expected, response.text)
        data = response.json()
        read = api.get("/orders/" + data["id"])
        read.raise_for_status()
        doc = read.json()
        self.assertEqual(doc["tenant"], tenant)
        self.assertEqual(doc["http_status"], expected)
        self.assertEqual(doc["trace_id"], data["trace_id"])
        self.assertTrue(all(e["trace_id"] == doc["trace_id"] for e in doc["events"]))
        self.assertEqual(doc["status"], "confirmed" if expected == 201 else "failed")
        return doc

    def test_live_evidence(self):
        import asyncio
        from unittest.mock import patch

        from clientops.decision import rule
        from clientops.gateway import gather
        from clientops.live import collect

        cases = [
            self.order(f"INC-{i:03}", expected=code)
            for i, code in enumerate([500, 504, 503, 409, 409, 502, 403, 500], 1)
        ]
        env = {
            "COMMERCE_GRAFANA_PORT": setting("COMMERCE_GRAFANA_PORT", "13000"),
            "CLIENTOPS_VIEWER_PASSWORD": credential("CLIENTOPS_VIEWER_PASSWORD"),
        }
        with patch.dict(os.environ, env):
            for case in cases:
                trace = case["trace_id"]
                deadline = time.monotonic() + 60
                while True:
                    obs = collect("north", trace, "obs")
                    logs = collect("north", trace, "deploy")
                    signals = {r.signal for r in obs + logs}
                    if {"trace", "metric"} <= signals and (
                        not case["events"] or "log_" + case["result"]["error"] in signals
                    ):
                        break
                    if time.monotonic() > deadline:
                        self.fail(str(signals))
                    time.sleep(2)
                if case["events"]:
                    self.assertEqual(rule(obs + logs).verdict, "checkout_failure")
                    self.assertEqual(rule(obs).verdict, "insufficient_evidence")
                else:
                    self.assertFalse(logs)
                    self.assertEqual(rule(obs + logs).verdict, "insufficient_evidence")
        scenario = "live:" + cases[1]["trace_id"]
        for role in ("diagnostics", "changes"):
            self.assertFalse(asyncio.run(gather(role, "south", scenario)))
            self.assertTrue(asyncio.run(gather(role, "north", scenario)))

    def test_workspace_telemetry(self):
        import asyncio

        from clientops.checkout import Checkout, generate
        from clientops.decision import rule
        from clientops.gateway import gather

        tenant, other = ("org_" + uuid4().hex for _ in range(2))
        with httpx.Client(base_url=self.url, trust_env=False) as api:
            forged = api.post(
                "/checkout", headers={"Authorization": "Bearer " + tenant + "." + "0" * 64}, json={}
            )
            self.assertEqual(forged.status_code, 401)
        case = generate(tenant, Checkout(ticket="Quote failed", fault="INC-006"))
        deadline = time.monotonic() + 60
        while True:
            rows = []
            for role in ("diagnostics", "changes"):
                rows.extend(asyncio.run(gather(role, tenant, case.scenario)))
            if {"metric", "trace", "config", "log_invalid_quote", "span_invalid_quote"} <= {
                r.signal for r in rows
            }:
                break
            if time.monotonic() > deadline:
                self.fail(str([r.signal for r in rows]))
            time.sleep(2)
        self.assertEqual(rule(rows).verdict, "checkout_failure")
        for role in ("diagnostics", "changes"):
            self.assertFalse(asyncio.run(gather(role, other, case.scenario)))

    def test_healthy(self):
        doc = self.order(sku="bag", quantity=2)
        self.assertEqual(doc["result"]["total_cents"], 5300)
        self.assertEqual([p["amount_cents"] for p in doc["payments"]], [5300])
        self.assertEqual(
            {r["service"] for r in doc["events"]},
            {"gateway", "checkout", "payment", "shipping", "inventory"},
        )

    def test_faults(self):
        for i, (code, reason) in enumerate(
            [
                (500, "missing_CHECKOUT_REGION"),
                (504, "shipping_timeout"),
                (503, "pool_exhausted"),
                (409, "express_checkout_without_carrier"),
                (409, "duplicate_charge"),
                (502, "invalid_quote"),
                (403, "merchant_shipping_disabled"),
                (500, "checkout_error"),
            ],
            1,
        ):
            with self.subTest(i=i):
                doc = self.order(f"INC-{i:03}", expected=code)
                self.assertEqual(doc["result"]["error"], reason)
                self.assertEqual(len(doc["payments"]), 2 if i == 5 else 0)
                if i == 8:
                    self.assertFalse(doc["events"])
                else:
                    self.assertIn("error", [e["event"] for e in doc["events"]])

    def test_comparisons(self):
        self.order("INC-001", version="v17")
        self.order("INC-004", version="v17")
        self.order("INC-002", version="v17", expected=504)
        self.order("INC-007", tenant="south")

    def test_tenant_and_validation(self):
        n = self.clients["north"]
        path = "/orders/" + self.order()["id"]
        self.assertEqual(self.clients["south"].get(path).status_code, 404)
        self.assertEqual(n.get(path, headers={"Authorization": "Bearer invalid"}).status_code, 401)
        for invalid in [{"quantity": 0}, {"tenant": "south"}, {"fault": "unknown"}]:
            self.assertEqual(n.post("/checkout", json=invalid).status_code, 422)

    def test_concurrent_replay(self):
        order_id = str(uuid4())
        with ThreadPoolExecutor(2) as pool:
            responses = list(
                pool.map(
                    lambda _: self.clients["north"].post("/checkout", json={"id": order_id}),
                    range(2),
                )
            )
        self.assertEqual(sorted(r.status_code for r in responses), [201, 409])
        self.assertEqual(
            len(self.clients["north"].get("/orders/" + order_id).json()["payments"]), 1
        )

    def test_telemetry(self):
        doc = self.order()
        trace_id = doc["trace_id"]
        url = "http://127.0.0.1:" + setting("COMMERCE_GRAFANA_PORT", "13000")
        with httpx.Client(
            base_url=url + "/api/datasources/proxy/uid/",
            auth=("admin", credential("COMMERCE_GRAFANA_PASSWORD")),
            trust_env=False,
            headers={"Accept": "application/json"},
            timeout=10,
        ) as grafana:
            deadline = time.monotonic() + 90
            while True:
                try:
                    trace = grafana.get("tempo/api/traces/" + trace_id).raise_for_status().json()
                    services = {
                        a["value"]["stringValue"]
                        for batch in trace["batches"]
                        for a in batch["resource"]["attributes"]
                        if a["key"] == "service.name"
                    }
                    self.assertTrue(
                        {
                            "commerce-" + s
                            for s in ["inventory", "payment", "gateway", "shipping", "checkout"]
                        }
                        <= services
                    )
                    logs = (
                        grafana.get(
                            "loki/loki/api/v1/query_range",
                            params={
                                "query": '{service_name="commerce-gateway"} |= "' + trace_id + '"'
                            },
                        )
                        .raise_for_status()
                        .json()
                    )
                    self.assertTrue(logs["data"]["result"])
                    for name in ("commerce_requests_total", "commerce_duration_seconds_count"):
                        result = (
                            grafana.get(
                                "prometheus/api/v1/query",
                                params={"query": name + '{component="gateway",status="201"}'},
                            )
                            .raise_for_status()
                            .json()
                        )
                        self.assertTrue(result["data"]["result"], name)
                    return
                except (httpx.HTTPError, AssertionError, KeyError, ValueError):
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(2)
