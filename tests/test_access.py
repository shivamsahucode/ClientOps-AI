import os
import subprocess
import sys
import tempfile
import time
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import text

from clientops.access import Access
from clientops.api import build
from clientops.capability import Verifier, issue
from clientops.dbconfig import credential, engine, setting
from clientops.identity import ORIGIN
from clientops.postgres import PostgresStore


class LoginForm(HTMLParser):
    action = None

    def handle_starttag(self, tag, attrs):
        if tag == "form" and dict(attrs).get("id") == "kc-form-login":
            self.action = dict(attrs)["action"]


def login(client, user):
    start = client.get("/auth/login", follow_redirects=False)
    with httpx.Client(trust_env=False, timeout=15) as browser:
        page = browser.get(start.headers["location"])
        # Match the browser's trusted loopback context in this isolated test client.
        assert page.url.host == "127.0.0.1"
        for cookie in browser.cookies.jar:
            cookie.secure = False
        form = LoginForm()
        form.feed(page.text)
        if (
            not form.action
            or urlsplit(form.action).netloc != urlsplit(start.headers["location"]).netloc
        ):
            raise AssertionError("Expected the local Keycloak login form")
        response = browser.post(
            form.action,
            data={"username": user, "password": setting("KC_" + user.upper().replace("-", "_"))},
        )
        if response.status_code != 302:
            raise AssertionError(f"Keycloak sign-in unsuccessful ({response.status_code})")
        location = response.headers["location"]
        if not location.startswith(ORIGIN + "/auth/callback?"):
            raise AssertionError("Unexpected callback")
        return client.get(location, follow_redirects=False)


class AgentCredentials(unittest.TestCase):
    def test_mounted_secret_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "key"
            with patch.dict(os.environ, {"DEMO_KEY": "fallback", "DEMO_KEY_FILE": str(path)}):
                with self.assertRaises(RuntimeError):
                    credential("DEMO_KEY")
                for value in ("first", "second"):
                    path.write_text(value, encoding="utf8")
                    self.assertEqual(credential("DEMO_KEY"), value)

    def test_single_use_bound_to_role_and_body(self):
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes_raw().hex()
        verify = Verifier(public, "critic")
        token = issue(key, "critic", "north", "case", "run", b"review")
        self.assertFalse(Verifier(public, "changes").verify(token, b"review"))
        self.assertFalse(verify.verify(token, b"other"))
        self.assertTrue(verify.verify(token, b"review"))
        self.assertFalse(verify.verify(token, b"review"))


@unittest.skipUnless(os.getenv("CLIENTOPS_TEST_ACCESS") == "1", "requires all Compose services")
class AccessTests(unittest.TestCase):
    def setUp(self):
        self.store = PostgresStore()
        self.addCleanup(self.store.close)
        self.access = Access(self.store)
        self.queue = "security-" + uuid4().hex
        self.client = self.enterContext(
            TestClient(
                build(self.store, None, {}, temporal=True, security=self.access, queue=self.queue),
                base_url=ORIGIN,
                headers={"Origin": ORIGIN},
            )
        )
        self.body = {"ticket": "demo", "scenario": "release"}

    def signin(self, user):
        self.assertEqual(login(self.client, user).status_code, 303)

    def test_identity_and_session(self):
        self.assertEqual(self.client.get("/incidents").status_code, 401)
        self.assertEqual(
            self.client.get("/auth/callback?state=bad&code=bad&iss=bad").status_code, 401
        )
        self.signin("north-auditor")
        self.assertEqual(self.client.get("/incidents").status_code, 200)
        self.assertEqual(
            self.client.get("/incidents", headers={"Authorization": "Bearer bogus"}).status_code,
            401,
        )
        self.assertEqual(self.client.post("/incidents", json=self.body).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/auth/logout", headers={"Origin": "https://example.invalid"}
            ).status_code,
            403,
        )
        self.client.post("/auth/logout", follow_redirects=False)
        self.assertEqual(self.client.get("/incidents").status_code, 401)

    def test_team_invites(self):
        import re

        email = uuid4().hex + "@example.test"
        path = "/team/invitations"
        self.signin("north-support")
        self.assertEqual(self.client.post(path, json={"email": email}).status_code, 403)
        self.signin("north-admin")
        self.assertEqual(
            self.client.post(path, json={"email": email, "role": "admin"}).status_code, 422
        )
        with patch("clientops.onboarding.smtplib.SMTP") as smtp:
            result = self.client.post(path, json={"email": email})
            self.assertEqual(result.status_code, 201)
            message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
            code = re.search(r"north\.[\w-]{43}", message.get_content()).group()
            self.assertNotIn(code, result.text)
        guest = dict(sub=str(uuid4()), email=email, email_verified=False, tenants=[])
        with patch("clientops.identity.Identity.authenticate", return_value=guest):

            def join():
                return self.client.post("/team/join", json={"code": code}).status_code

            self.assertEqual(join(), 403)
            guest.update(email_verified=True, email="wrong@example.test")
            self.assertEqual(join(), 403)
            guest.update(email=email)
            self.assertEqual(self.client.get("/dashboard").status_code, 403)
            self.assertEqual(join(), 200)
            self.assertEqual(self.client.get("/dashboard").json()["roles"], ["support"])
            self.assertEqual(self.client.post(path, json={"email": email}).status_code, 403)
            guest.update(sub=str(uuid4()))
            self.assertEqual(join(), 403)

    def test_knowledge_permissions(self):
        self.signin("north-support")
        self.assertEqual(self.client.get("/knowledge").status_code, 200)
        self.assertEqual(
            self.client.post("/knowledge", json=dict(title="Runbook", body="demo")).status_code, 403
        )
        self.assertEqual(
            self.client.post("/knowledge/" + str(uuid4()) + "/delete").status_code, 403
        )

    def test_knowledge(self):
        def workspace():
            auth.return_value = dict(
                sub=str(uuid4()),
                email=uuid4().hex + "@example.test",
                email_verified=True,
                tenants=[],
            )
            self.client.post(
                "/organizations", json={"name": "Lab", "workspace": "Support"}
            ).raise_for_status()

        def ask(query, generate=False):
            return (
                self.client.post("/knowledge/ask", json=dict(question=query, generate=generate))
                .raise_for_status()
                .json()
            )

        auth = self.enterContext(patch("clientops.identity.Identity.authenticate"))
        workspace()
        doc = dict(title="Payments", body="sample " * 190 + "For timeout verify billing queue.")
        identity = self.client.post("/knowledge", json=doc).raise_for_status().json()["id"]
        url = "/knowledge/" + identity
        self.assertEqual(self.client.get(url).json()["body"], doc["body"])
        self.assertEqual(self.client.get("/knowledge").json()[0]["id"], identity)
        self.assertEqual(ask("How to handle timeout?")["sources"][0]["part"], 2)
        from clientops.knowledge import Answer

        with patch(
            "clientops.knowledge.generate", return_value=Answer(answer="Check queue", citations=[1])
        ) as model:
            self.assertEqual(ask("timeout", True)["status"], "answered")
            self.assertEqual(ask("nonexistent", True)["status"], "empty")
            model.assert_called_once()
        self.client.post(
            "/knowledge", json=dict(doc, id=identity, body="Check Redis.")
        ).raise_for_status()
        self.assertEqual(ask("timeout")["sources"], [])
        self.assertTrue(ask("redis")["sources"])
        self.client.post(url + "/delete").raise_for_status()
        self.assertFalse(ask("redis")["sources"])
        other = self.client.post("/knowledge", json=doc).raise_for_status().json()["id"]
        workspace()
        self.assertEqual(self.client.get("/knowledge").json(), [])
        self.assertFalse(ask("timeout")["sources"])
        self.assertEqual(self.client.get("/knowledge/" + other).status_code, 404)
        self.assertEqual(self.client.post("/knowledge/" + other + "/delete").status_code, 404)
        self.assertEqual(self.client.post("/knowledge", json=dict(doc, id=other)).status_code, 404)

    def test_alert_channels(self):
        import hashlib
        import hmac
        import json

        def guest():
            return dict(
                sub=str(uuid4()),
                email=uuid4().hex + "@example.test",
                email_verified=True,
                tenants=[],
            )

        auth = self.enterContext(
            patch("clientops.identity.Identity.authenticate", return_value=guest())
        )

        def org():
            return (
                self.client.post("/organizations", json={"name": "Acme", "workspace": "Operations"})
                .raise_for_status()
                .json()["tenant"]
            )

        tenant = org()
        app = (
            self.client.post("/applications", json={"name": "Store"})
            .raise_for_status()
            .json()["id"]
        )
        base = f"/applications/{app}/alerts/production/"
        hook = f"/hooks/{tenant}/{app}/production/"

        def channel(name):
            return self.client.post(base + name + "/rotate").raise_for_status().json()["key"]

        def submit(name, payload, key):
            return self.client.post(
                hook + name, json=payload, headers={"Authorization": "Bearer " + key}
            )

        payload = dict(event_id="a", title="Unavailable token=secret", severity="critical")
        key = channel("webhook")
        self.assertEqual(submit("webhook", payload, "bad").status_code, 401)
        self.assertEqual(submit("webhook", dict(payload, tenant="north"), key).status_code, 422)
        case = submit("webhook", payload, key).raise_for_status().json()["ids"][0]
        self.assertEqual(submit("webhook", payload, key).json()["ids"], [case])
        self.client.post(base + "webhook/revoke").raise_for_status()
        self.assertEqual(submit("webhook", payload, key).status_code, 401)
        path = "/incidents/" + case
        self.assertEqual(self.client.post(path + "/investigate").status_code, 409)
        item = self.client.get(path + "/alert").json()
        self.assertIsNone(item["investigation"]["candidate"])
        self.assertFalse(item["investigation"]["exact"])
        from clientops.alert_agents import execute

        job = self.client.post(path + "/agents").raise_for_status().json()["id"]
        self.assertEqual(self.client.post(path + "/agents").status_code, 409)
        execute(self.store, self.access, tenant, case, job)
        result = self.client.get(path + "/alert").json()["ai_job"]
        self.assertEqual(result["status"], "insufficient")
        self.assertNotIn("subject", result)
        self.assertNotIn("roles", result)
        self.assertEqual(item["priority"], "P1")
        self.assertNotIn("secret", item["ticket"])
        for action in ("assign", "acknowledge", "resolve"):
            self.client.post(
                path + "/triage", json={"action": action, "team": "Platform"}
            ).raise_for_status()
        self.assertEqual(self.client.get(path).json()["status"], "resolved")
        self.assertEqual(self.client.post(path + "/agents").status_code, 409)
        self.assertEqual(self.client.get("/alerts?resolved=true").json()[0]["team"], "Platform")
        key = channel("alertmanager")
        alert = dict(
            status="firing",
            labels=dict(alertname="HighCPU", severity="warning"),
            startsAt="2026-01-01T00:00:00Z",
        )
        for status in ("firing", "resolved"):
            alert["status"] = status
            submit("alertmanager", {"alerts": [alert]}, key).raise_for_status()
        self.assertEqual(self.client.get("/alerts").json(), [])
        key = channel("github")
        raw = json.dumps(
            dict(
                action="opened",
                repository=dict(full_name="team/demo"),
                issue=dict(number=7, title="Missing order"),
            )
        ).encode()
        headers = {
            "X-GitHub-Event": "issues",
            "X-Hub-Signature-256": "sha256="
            + hmac.new(key.encode(), raw, hashlib.sha256).hexdigest(),
        }
        self.assertEqual(
            self.client.post(hook + "github", headers=headers, content=raw + b" ").status_code, 401
        )
        self.client.post(hook + "github", headers=headers, content=raw).raise_for_status()
        self.client.post(
            hook + "email",
            headers={"Authorization": "Bearer " + channel("email")},
            content=b"Subject: Customer report\nMessage-ID: <1@local>\n\nprivate body",
        ).raise_for_status()
        self.client.post(base + "support", json=payload).raise_for_status()
        inbox = self.client.get("/alerts").json()
        self.assertEqual({r["source"] for r in inbox}, {"github", "email", "support"})
        self.assertNotIn("private body", str(inbox))
        auth.return_value = guest()
        org()
        self.assertEqual(self.client.get("/alerts").json(), [])
        self.assertEqual(self.client.get(path + "/alert").status_code, 404)
        self.assertEqual(self.client.post(path + "/agents").status_code, 404)
        self.assertEqual(self.client.post(base + "email/rotate").status_code, 404)

    def test_otlp(self):
        import gzip

        from clientops.telemetry import TYPES

        self.signin("north-admin")
        app = (
            self.client.post("/applications", json={"name": uuid4().hex})
            .raise_for_status()
            .json()["id"]
        )
        path = f"/applications/{app}/telemetry/production"

        def rotate():
            reply = self.client.post(path + "/rotate").raise_for_status()
            self.assertEqual(reply.headers["cache-control"], "no-store")
            return reply.json()["token"]

        key = rotate()

        def send(signal, body, token=key):
            return self.client.post(
                "/v1/" + signal, json=body, headers={"Authorization": "Bearer " + token}
            )

        def resource(service):
            return {
                "attributes": [
                    {"key": "service.name", "value": {"stringValue": service}},
                    {"key": "tenant", "value": {"stringValue": "south"}},
                ]
            }

        trace = "ab" * 16
        span = "cd" * 8
        payload = {
            "resourceSpans": [
                {
                    "resource": resource("web"),
                    "scopeSpans": [
                        {
                            "spans": [
                                {
                                    "traceId": trace,
                                    "spanId": span,
                                    "name": "private-data",
                                    "startTimeUnixNano": "10",
                                    "endTimeUnixNano": "1000010",
                                    "attributes": [
                                        {
                                            "key": "http.response.status_code",
                                            "value": {"intValue": "503"},
                                        }
                                    ],
                                }
                            ]
                        }
                    ],
                }
            ]
        }
        self.assertEqual(
            send("traces", payload, key.replace("production", "staging")).status_code, 401
        )
        self.assertEqual(send("traces", payload).status_code, 200)
        send("traces", payload).raise_for_status()
        alerts = [x for x in self.client.get("/alerts").json() if x["application_id"] == app]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["occurrences"], 2)
        self.assertEqual(alerts[0]["trace_id"], trace)
        log = TYPES["logs"]()
        group = log.resource_logs.add()
        group.resource.attributes.add(key="service.name").value.string_value = "billing"
        row = group.scope_logs.add().log_records.add(
            severity_number=17, trace_id=bytes.fromhex(trace)
        )
        row.body.string_value = "private-data"
        self.client.post(
            "/v1/logs",
            content=gzip.compress(log.SerializeToString()),
            headers={
                "Content-Type": "application/x-protobuf",
                "Content-Encoding": "gzip",
                "Authorization": "Bearer " + key,
            },
        ).raise_for_status()
        metrics = {
            "resourceMetrics": [
                {
                    "resource": resource("web"),
                    "scopeMetrics": [
                        {"metrics": [{"name": "orders", "sum": {"dataPoints": [{"asInt": "7"}]}}]}
                    ],
                }
            ]
        }
        send("metrics", metrics).raise_for_status()
        feed = self.client.get(path).raise_for_status()
        self.assertNotIn("private-data", feed.text)
        self.assertNotIn(key, feed.text)
        self.assertEqual(len(feed.json()["summary"]), 3)
        spans = self.client.get(path + "?signal=traces").raise_for_status().json()["rows"]
        self.assertEqual([r["detail"]["http"] for r in spans], [503, 503])
        report = (
            self.client.get("/incidents/" + alerts[0]["case_id"] + "/alert")
            .raise_for_status()
            .json()["investigation"]
        )
        self.assertEqual(report["candidate"], "web")
        from clientops.alert_agents import execute
        from clientops.knowledge import Answer

        case = alerts[0]["case_id"]
        alert_url = "/incidents/" + case
        job = self.client.post(alert_url + "/agents").raise_for_status().json()["id"]
        with patch(
            "clientops.knowledge.generate",
            return_value=Answer(answer="Inspect web latency", citations=[1]),
        ) as model:
            execute(self.store, self.access, "north", case, job)
            execute(self.store, self.access, "north", case, job)
            model.assert_called_once()
        result = self.client.get(alert_url + "/alert").json()["ai_job"]
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["baseline"]["recent_failed"], 1)
        self.assertNotIn("private-data", str(result))
        self.assertEqual(report["failed"], 1)
        self.assertEqual(report["log_services"], ["billing"])
        self.assertNotIn("private-data", str(report))
        self.assertEqual(self.client.get(path + "?signal=bad").status_code, 422)
        self.assertEqual(feed.json()["rows"][0]["detail"]["value"], 7)
        rows = self.client.get(path + "?trace=" + trace).json()["rows"]
        self.assertEqual({r["service"] for r in rows}, {"billing", "web"})
        self.assertTrue(all(r["failed"] for r in rows))
        self.assertFalse(self.client.get(path.replace("production", "staging")).json()["rows"])
        self.assertEqual(
            send("logs", {"resourceLogs": [{"resource": resource("../bad")}]}).status_code, 400
        )
        self.assertEqual(send("logs", {"test": "a" * 1048576}).status_code, 413)
        send("traces", payload).raise_for_status()
        self.assertEqual(self.client.get(alert_url + "/alert").json()["ai_job"]["status"], "stale")
        new = rotate()
        self.assertEqual(send("traces", payload).status_code, 401)
        self.client.post(path + "/revoke").raise_for_status()
        self.assertEqual(send("traces", payload, new).status_code, 401)
        self.signin("north-support")
        self.assertEqual(self.client.post(alert_url + "/agents").status_code, 403)
        self.assertEqual(self.client.post(path + "/rotate").status_code, 403)
        self.assertEqual(self.client.get(path).status_code, 200)
        self.signin("south-investigator")
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_service_catalog(self):
        self.signin("north-support")
        self.client.get("/applications").raise_for_status()
        self.assertEqual(self.client.post("/applications", json={"name": "No"}).status_code, 403)

        def guest():
            return dict(
                sub=str(uuid4()),
                email=uuid4().hex + "@example.test",
                email_verified=True,
                tenants=[],
            )

        auth = self.enterContext(
            patch("clientops.identity.Identity.authenticate", return_value=guest())
        )

        def post(path, data=None):
            return self.client.post(path, json=data or {})

        def org():
            return (
                post("/organizations", {"name": "Company", "workspace": "Apps"})
                .raise_for_status()
                .json()["tenant"]
            )

        tenant = org()

        def catalog():
            return self.client.get("/applications").raise_for_status().json()

        app = post("/applications", {"name": "Store"}).raise_for_status().json()["id"]
        self.assertEqual(post("/applications", {"name": " store "}).status_code, 409)
        path = "/applications/" + app
        url = path + "/services"
        base = dict(
            name="billing",
            environment="production",
            monitoring=["prometheus", "tempo"],
            repositories=["team/api", "team/web"],
        )
        self.assertEqual(post(url, dict(base, repositories=["../bad"])).status_code, 422)
        billing = post(url, base).raise_for_status().json()["id"]
        staging = post(url, dict(base, environment="staging")).raise_for_status().json()["id"]
        for dep in (billing, staging):
            self.assertEqual(post(url, dict(base, id=billing, dependencies=[dep])).status_code, 422)
        checkout = (
            post(url, dict(base, name="checkout", dependencies=[billing]))
            .raise_for_status()
            .json()["id"]
        )
        self.assertEqual(post(url + "/" + billing + "/remove").status_code, 409)
        self.assertEqual(post(path + "/remove").status_code, 409)
        check = path + "/health/production"
        if os.getenv("CLIENTOPS_TEST_COMMERCE") == "1":
            self.assertEqual(
                post(check).raise_for_status().json(), {"checked": 2, "available": True}
            )
            self.assertTrue(all(s["health"] == "unknown" for s in catalog()[0]["services"]))
        labels = dict(tenant=tenant, application=app, environment="production", service="billing")
        rows = [
            dict(metric=labels, value=[1, "1"]),
            dict(metric=dict(labels, tenant="north"), value=[1, "0"]),
            dict(metric=dict(labels, service="checkout"), value=[1, "0"]),
        ]
        with patch(
            "clientops.applications.telemetry_get",
            return_value=httpx.Response(
                200,
                request=httpx.Request("GET", "https://lab"),
                json={"status": "success", "data": {"result": rows}},
            ),
        ) as query:
            post(check).raise_for_status()
            self.assertIn(tenant, query.call_args.kwargs["params"]["query"])
        states = {s["id"]: s["health"] for s in catalog()[0]["services"]}
        self.assertEqual(states, {billing: "up", checkout: "down", staging: "unknown"})
        with patch(
            "clientops.applications.telemetry_get", side_effect=httpx.ConnectError("private")
        ):
            self.assertFalse(post(check).raise_for_status().json()["available"])
        self.assertEqual(post(url, dict(base, id=checkout, name="checkout")).status_code, 200)
        post(url + "/" + billing + "/remove").raise_for_status()
        post("/applications", dict(id=app, name="Shop")).raise_for_status()
        self.assertEqual(catalog()[0]["name"], "Shop")
        auth.return_value = guest()
        other = org()
        self.assertEqual(catalog(), [])
        self.assertEqual(post(url, base).status_code, 404)
        self.assertEqual(post(check).status_code, 404)
        with self.store.connection(other) as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM services")), 0)

    def test_integrations(self):
        from clientops.integrations import agent_settings, crypt, github_settings

        self.signin("north-support")
        self.assertEqual(self.client.get("/integrations").status_code, 403)
        self.assertEqual(self.client.post("/integrations/github/save", json={}).status_code, 403)

        def guest():
            return dict(
                sub=str(uuid4()),
                email=uuid4().hex + "@example.test",
                email_verified=True,
                tenants=[],
            )

        auth = self.enterContext(
            patch("clientops.identity.Identity.authenticate", return_value=guest())
        )

        def post(url, data=None):
            return self.client.post("/integrations/" + url, json=data or {})

        def org():
            return (
                self.client.post(
                    "/organizations", json={"name": "Integrations", "workspace": "Demo"}
                )
                .raise_for_status()
                .json()["tenant"]
            )

        tenant = org()
        config = dict(
            repository="team/demo",
            environment="production",
            token="test-reader",
            publisher="test-writer",
        )
        self.assertEqual(post("github/save", dict(config, tenant="north")).status_code, 422)
        self.assertEqual(
            post("github/save", dict(config, publisher=config["token"])).status_code, 422
        )
        self.assertEqual(
            post("tempo/save", dict(endpoint="http://127.0.0.1:8000", token="secret")).status_code,
            422,
        )
        post("github/save", config).raise_for_status()
        listing = self.client.get("/integrations").raise_for_status()
        self.assertNotIn("test-reader", listing.text)
        self.assertNotIn("test-writer", listing.text)
        with self.store.connection(tenant) as db:
            sealed = db.scalar(text("SELECT sealed FROM integrations WHERE provider='github'"))
            self.assertNotIn(b"test-reader", bytes(sealed))
            with self.assertRaises(RuntimeError):
                crypt("north", "github", sealed=sealed)
            self.assertEqual(github_settings(db, tenant), config)
        env = agent_settings(tenant, "deploy")
        self.assertEqual(env["GH_READ_TOKEN"], "test-reader")
        self.assertNotIn("test-writer", str(env))
        self.assertNotIn("GH_READ_TOKEN", agent_settings(tenant, "obs"))
        post("github/save", dict(config, token="replacement")).raise_for_status()
        self.assertEqual(agent_settings(tenant, "deploy")["GH_READ_TOKEN"], "replacement")
        post("github/disconnect").raise_for_status()
        self.assertNotIn("GH_READ_TOKEN", agent_settings(tenant, "deploy"))
        self.assertEqual(post("github/test").status_code, 409)
        for provider in ("prometheus", "loki", "tempo"):
            post(provider + "/save", {"endpoint": "lab"}).raise_for_status()
            if os.getenv("CLIENTOPS_TEST_COMMERCE") == "1":
                self.assertEqual(post(provider + "/test").json(), {"status": "healthy"}, provider)
        post("loki/disconnect").raise_for_status()
        self.assertIn("disabled", agent_settings(tenant, "deploy")["CLIENTOPS_ROUTES"])
        auth.return_value = guest()
        org()
        self.assertTrue(
            all(r["mode"] == "default" for r in self.client.get("/integrations").json())
        )

    def test_workspace_lifecycle(self):
        import re

        def guest():
            return dict(
                sub=str(uuid4()),
                email=uuid4().hex + "@example.test",
                email_verified=True,
                tenants=[],
            )

        owner, person, outsider = guest(), guest(), guest()
        details = {"name": "Acme", "workspace": "Operations"}
        with patch("clientops.identity.Identity.authenticate", return_value=owner) as auth:

            def post(url, data):
                return self.client.post(url, json=data)

            self.assertEqual(post("/organizations", dict(details, tenant="north")).status_code, 422)
            tenant = post("/organizations", details).raise_for_status().json()["tenant"]
            self.assertEqual(post("/organizations", details).status_code, 403)
            self.assertEqual(self.client.get("/dashboard").json()["organization"], details)
            self.assertEqual(post("/workspace", dict(details, workspace="New")).status_code, 200)
            self.assertEqual(
                post("/incidents", dict(self.body, scenario="live:" + "a" * 32)).status_code, 403
            )
            sample = {"ticket": "Checkout failed", "fault": "INC-006"}
            self.assertEqual(
                post("/incidents/checkout", dict(sample, tenant="north")).status_code, 422
            )
            with patch("clientops.api.generate", side_effect=RuntimeError("private")):
                failed = post("/incidents/checkout", sample)
                self.assertEqual(failed.status_code, 503)
                self.assertNotIn("private", failed.text)
            if os.getenv("CLIENTOPS_TEST_COMMERCE") == "1":
                live = post("/incidents/checkout", sample).raise_for_status().json()
                self.assertRegex(live["scenario"], "^live:[0-9a-f]{32}$")
            case = post("/incidents", self.body).raise_for_status().json()["id"]
            with patch("clientops.onboarding.smtplib.SMTP") as smtp:
                post("/team/invitations", {"email": person["email"]}).raise_for_status()
                message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
                code = re.search(r"org_[0-9a-f]{32}\.[\w-]{43}", message.get_content()).group()
            auth.return_value = person
            post("/team/join", {"code": code}).raise_for_status()
            self.assertEqual(self.client.get("/team/members").status_code, 403)
            auth.return_value = owner
            roster = self.client.get("/team/members").json()

            def change(uid, role):
                return post("/team/members/" + uid, {"role": role}).status_code

            self.assertEqual(change(roster[0]["id"], "support"), 404)
            uid = roster[1]["id"]
            self.assertEqual(change(uid, "investigator"), 200)
            auth.return_value = person
            self.assertEqual(self.client.get("/dashboard").json()["roles"], ["investigator"])
            grant = self.access.delegate(tenant, case, person["sub"], ["investigator"])
            self.access.bind(tenant, case, str(uuid4()), grant)
            auth.return_value = owner
            self.assertEqual(change(uid, "disabled"), 200)
            auth.return_value = person
            self.assertEqual(self.client.get("/dashboard").status_code, 403)
            self.assertEqual(post("/incidents/checkout", sample).status_code, 403)
            auth.return_value = outsider
            other = post("/organizations", details).raise_for_status().json()["tenant"]
            self.assertNotEqual(tenant, other)
            self.assertEqual(self.client.get("/incidents/" + case).status_code, 404)
            self.assertEqual(change(uid, "admin"), 404)
            with self.store.connection(other) as db:
                self.assertEqual(db.scalar(text("SELECT count(*) FROM incidents")), 0)
                self.assertEqual(db.scalar(text("SELECT count(*) FROM workspace_members")), 1)

    def test_dashboard(self):
        self.assertEqual(self.client.get("/dashboard").status_code, 401)
        self.signin("north-support")
        case = self.client.post("/incidents", json=self.body).json()["id"]
        self.assertEqual(self.client.get("/dashboard").json()["tenant"], "north")
        self.assertEqual(self.client.get("/dashboard/cases?q=" + case).json()[0]["id"], case)
        self.assertEqual(self.client.get("/dashboard/evaluation").status_code, 403)
        self.assertEqual(self.client.get("/dashboard/audit").status_code, 403)
        self.assertEqual(self.client.get("/dashboard/cases?offset=-1").status_code, 422)
        self.signin("south-investigator")
        self.assertEqual(self.client.get("/dashboard/cases?q=" + case).json(), [])
        self.assertEqual(self.client.get("/dashboard/agents?case=" + case).json(), [])
        self.assertEqual(self.client.get("/dashboard/evidence?q=" + case).json(), [])
        self.signin("north-auditor")
        self.assertEqual(self.client.get("/dashboard/audit").status_code, 200)
        summary = self.client.get("/dashboard/evaluation").raise_for_status().json()
        self.assertGreaterEqual(summary["denied"], 1)
        for part, total in (
            ("reproduced", "candidates"),
            ("passed", "candidates"),
            ("recovered", "interrupted"),
            ("accepted", "decisions"),
        ):
            self.assertLessEqual(summary[part], summary[total])

    def test_support_and_cross_tenant(self):
        self.signin("north-support")
        case = self.client.post("/incidents", json=self.body).json()["id"]
        self.assertEqual(self.client.post(f"/incidents/{case}/investigate").status_code, 403)
        self.signin("south-investigator")
        self.assertEqual(self.client.get(f"/incidents/{case}").status_code, 404)
        self.assertEqual(self.client.post(f"/incidents/{case}/investigate").status_code, 404)

    def test_fail_closed(self):
        self.signin("north-investigator")
        self.access.url = "http://127.0.0.1:1/unavailable"
        self.assertEqual(self.client.post("/incidents", json=self.body).status_code, 503)

    def test_policy_boundaries(self):
        subject = "b9351fe0-96ee-412c-b575-0b3fa0121410"
        with self.assertRaises(PermissionError):
            self.access.check("north", subject, ["admin"], "create")
        with self.assertRaises(PermissionError):
            self.access.check("north", subject, ["investigator"], "cancel")
        with self.assertRaises(PermissionError):
            self.access.check(
                "north",
                subject,
                ["investigator"],
                "execute",
                agent="critic",
                tool="obs",
                scenario="thin",
                resource_scenario="thin",
                status="running",
            )
        with self.assertRaises(PermissionError):
            self.access.bind("north", uuid4().hex, str(uuid4()), None)

    def test_expired_delegation_and_tenant_isolation(self):
        self.signin("north-investigator")
        case = self.client.post("/incidents", json=self.body).json()["id"]
        subject = "b9351fe0-96ee-412c-b575-0b3fa0121410"
        grant = self.access.delegate("north", case, subject, ["investigator"])
        run = str(uuid4())
        self.access.bind("north", case, run, grant)
        with self.assertRaises(PermissionError):
            self.access.bind("north", case, str(uuid4()), grant)
        with self.store.connection("south") as db:
            for table in ("access_log", "delegations"):
                self.assertEqual(
                    db.scalar(text(f"SELECT count(*) FROM {table} WHERE case_id=:c"), dict(c=case)),
                    0,
                )
        owner = engine("owner")
        self.addCleanup(owner.dispose)
        with owner.begin() as db:
            db.execute(
                text("UPDATE delegations SET expires_at=now() WHERE id=CAST(:g AS uuid)"),
                dict(g=grant),
            )
        with self.assertRaises(PermissionError):
            self.access.principal("north", case, run)

    @unittest.skipUnless(os.getenv("CLIENTOPS_TEST_COMMERCE") == "1", "requires Docker image")
    def test_verified_candidate(self):
        from test_remediation import REPO, reviewed

        doc = reviewed()
        self.signin("north-investigator")
        case = self.client.post(
            "/incidents", json={"scenario": doc["scenario"], "ticket": "test"}
        ).json()["id"]
        path = f"/incidents/{case}/remediation"
        self.assertEqual(self.client.post(path).status_code, 409)
        result = doc["result"]
        result["hypothesis"] = result["review"]
        self.assertTrue(self.store.transition("north", case, "new", "running", "started"))
        self.assertTrue(
            self.store.transition("north", case, "running", "reviewed", "reviewed", result)
        )
        self.signin("north-support")
        self.assertEqual(self.client.post(path).status_code, 403)
        self.signin("south-investigator")
        self.assertEqual(self.client.post(path).status_code, 404)
        self.signin("north-investigator")
        with patch.dict(os.environ, CLIENTOPS_NORTH_GITHUB_REPO=REPO):
            response = self.client.post(path)
            self.assertEqual(response.status_code, 200, response.text)
            with patch("clientops.remediation.engineer", side_effect=AssertionError("repeated")):
                self.assertEqual(self.client.post(path).json(), response.json())
        self.assertEqual(response.json()["status"], "awaiting_human_review")
        saved = self.store.get("north", case)
        self.assertEqual([e["stage"] for e in saved["timeline"]].count("candidate_verified"), 1)
        self.assertIsNone(self.store.candidate("south", case, saved["run_id"]))

    @unittest.skipUnless(os.getenv("CLIENTOPS_TEST_COMMERCE") == "1", "requires Docker image")
    def test_workspace_draft(self):
        from test_remediation import REPO, reviewed

        from clientops import publisher
        from clientops.models import Incident
        from clientops.workspaces import enroll

        def guest():
            return dict(
                sub=str(uuid4()),
                email=uuid4().hex + "@example.test",
                email_verified=True,
                tenants=[],
            )

        owner, author, second, outsider = [guest() for _ in range(4)]
        auth = self.enterContext(
            patch("clientops.identity.Identity.authenticate", return_value=owner)
        )

        def post(path, body):
            return self.client.post(path, json=body)

        def org():
            return (
                post("/organizations", {"name": "Lab", "workspace": "Reviews"})
                .raise_for_status()
                .json()["tenant"]
            )

        tenant = org()
        with self.store.connection(tenant) as db:
            for user in (author, second):
                enroll(db, tenant, user)
        members = {m["email"]: m["id"] for m in self.client.get("/team/members").json()}

        def assign(user, role):
            auth.return_value = owner
            post("/team/members/" + members[user["email"]], {"role": role}).raise_for_status()
            auth.return_value = user

        assign(author, "investigator")
        doc = reviewed(tenant=tenant)
        case = self.store.create(tenant, Incident(ticket="Quote", scenario=doc["scenario"]))
        result = doc["result"]
        result["hypothesis"] = result["review"]
        self.store.transition(tenant, case, "new", "running", "started")
        self.store.transition(tenant, case, "running", "reviewed", "reviewed", result)
        prefix = "CLIENTOPS_" + tenant.upper() + "_GITHUB_"
        self.enterContext(patch.dict(os.environ, {prefix + "REPO": REPO}))
        base = "/incidents/" + case
        report = post(base + "/remediation", {}).raise_for_status().json()
        self.assertEqual(report["test"]["tenant"], tenant)
        path = base + "/patches/" + report["patch_id"]
        self.assertEqual(self.client.get(path).status_code, 403)
        assign(second, "reviewer")
        binding = self.client.get(path).raise_for_status().json()["binding"]
        decision = {"decision": "approved", "binding": binding}
        remote = self.enterContext(patch.object(publisher, "publish", return_value=("b" * 40, 99)))
        self.assertEqual(post(path + "/decision", decision).status_code, 403)
        post(
            path + "/decision", dict(decision, decision="escalated", note="Review")
        ).raise_for_status()
        assign(author, "approver")
        self.assertEqual(post(path + "/decision", decision).status_code, 403)
        assign(second, "approver")
        with patch.dict(os.environ, {prefix + "REPO": "other/repo"}):
            self.assertEqual(post(path + "/decision", decision).status_code, 409)
        remote.assert_not_called()
        receipt = post(path + "/decision", decision).raise_for_status().json()
        self.assertEqual(receipt["url"], "https://github.com/team/demo/pull/99")
        self.assertEqual(post(path + "/draft", binding).json(), receipt)
        remote.assert_called_once()
        self.assertEqual(remote.call_args.args[2], tenant)
        assign(second, "support")
        self.assertEqual(post(path + "/draft", binding).status_code, 403)
        auth.return_value = outsider
        other = org()
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/reviews").json()["items"], [])
        with self.store.connection(other) as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM draft_receipts")), 0)

    def review_case(self):
        from test_remediation import REPO, reviewed

        from clientops import remediation as qa
        from clientops.models import Incident

        doc = reviewed()
        case = self.store.create("north", Incident(ticket="review test", scenario=doc["scenario"]))
        result = doc["result"]
        result["hypothesis"] = result["review"]
        self.store.transition("north", case, "new", "running", "started")
        self.store.transition("north", case, "running", "reviewed", "reviewed", result)
        with (
            patch.dict(os.environ, CLIENTOPS_NORTH_GITHUB_REPO=REPO),
            patch.object(qa.subprocess, "check_output", return_value="sha256:" + "1" * 64),
            patch.object(qa, "run_sandbox") as sandbox,
        ):
            checks = dict(
                unit=True,
                covered=8,
                lines=10,
                ns=100_000,
                dependencies=True,
                controls=dict(
                    legacy=True,
                    current=True,
                    missing_region=True,
                    merchant_block=True,
                    invalid_fees=True,
                    reject_unknown=True,
                ),
            )
            sandbox.side_effect = [
                dict(checks, observed=["invalid_quote", 0, 1], regression="failed"),
                dict(checks, observed=["ok", 1, 1], regression="passed"),
            ]
            report = qa.engineer(doc)
        run = self.store.get("north", case)["run_id"]
        saved = self.store.candidate("north", case, run, report)
        return f"/incidents/{case}/patches/" + saved["patch_id"]

    def test_review_boundaries_and_retry(self):
        from test_remediation import REPO

        from clientops import publisher

        path = self.review_case()
        self.signin("north-investigator")
        self.assertEqual(self.client.get("/reviews").status_code, 403)
        self.signin("south-investigator")
        self.assertEqual(self.client.get(path).status_code, 404)
        self.signin("north-reviewer")
        items = self.client.get("/reviews").json()["items"]
        detail = self.client.get(path).json()
        binding = detail["binding"]
        self.assertIn(binding, [i["binding"] for i in items])
        self.assertEqual(detail["ticket"], "review test")
        data = dict(binding=binding, decision="approved")
        self.assertEqual(self.client.post(path + "/decision", json=data).status_code, 403)
        res = self.client.post(
            path + "/decision", json=dict(data, decision="escalated", note="Please review")
        )
        self.assertEqual(res.json()["status"], "escalated")
        self.signin("north-approver")
        with (
            patch.dict(os.environ, CLIENTOPS_NORTH_GITHUB_REPO=REPO),
            patch.object(publisher, "publish") as remote,
        ):
            self.assertEqual(self.client.post(path + "/draft", json=binding).status_code, 409)
            for key, bad in [
                ("repository", "team/other"),
                ("base_revision", "a" * 40),
                ("digest", "a" * 64),
                ("patch_id", str(uuid4())),
            ]:
                altered = dict(data, binding=dict(binding, **{key: bad}))
                self.assertEqual(
                    self.client.post(path + "/decision", json=altered).status_code, 409
                )
            remote.assert_not_called()
            remote.side_effect = [publisher.PublicationError("test outage"), ("b" * 40, 77)]
            pending = self.client.post(path + "/decision", json=data).json()
            self.assertEqual(pending["status"], "approved")
            self.assertIn("publication_error", pending)
            self.assertEqual(self.client.post(path + "/decision", json=data).status_code, 409)
            receipt = self.client.post(path + "/draft", json=binding).json()
            self.assertEqual(receipt["url"], "https://github.com/team/demo/pull/77")
            self.assertEqual(self.client.post(path + "/draft", json=binding).json(), receipt)
            self.assertEqual(remote.call_count, 2)
            stages = [e["stage"] for e in self.client.get(path).json()["audit"]]
            self.assertEqual(
                stages,
                [
                    "candidate_verified",
                    "review_escalated",
                    "patch_approved",
                    "draft_pending",
                    "draft_created",
                ],
            )
            with self.store.connection("south") as db:
                self.assertEqual(
                    db.scalar(text("SELECT count(*) FROM draft_receipts WHERE tenant='north'")), 0
                )

    def test_non_approval_never_publishes(self):
        self.signin("north-approver")
        with patch("clientops.publisher.publish") as remote:
            for action in ["rejected", "revision_requested"]:
                path = self.review_case()
                binding = self.client.get(path).json()["binding"]
                data = dict(binding=binding, decision=action, note="Missing coverage")
                self.assertEqual(
                    self.client.post(path + "/decision", json=data).json()["status"], action
                )
                self.assertEqual(self.client.post(path + "/draft", json=binding).status_code, 409)
            remote.assert_not_called()

    def test_secured_temporal_investigation(self):
        worker = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "from clientops.worker import agents_at,serve,AgentClient,asyncio;import sys\nwith agents_at(18520,secure=True) as cfg: asyncio.run(serve(AgentClient(cfg),sys.argv[1]))",
                self.queue,
            ]
        )
        self.addCleanup(worker.wait, 10)
        self.addCleanup(worker.kill)
        self.signin("north-investigator")
        case = self.client.post("/incidents", json=self.body).json()["id"]
        path = f"/incidents/{case}"
        self.assertEqual(self.client.post(path + "/investigate").status_code, 202)
        for _ in range(120):
            self.assertIsNone(worker.poll())
            doc = self.client.get(path).json()
            if doc["status"] in ("failed", "reviewed"):
                break
            time.sleep(0.5)
        self.assertEqual(doc["status"], "reviewed")
        self.assertEqual(doc["result"]["review"]["verdict"], "release_config")
        with self.store.connection("north") as db:
            actions = db.scalars(
                text("""SELECT action FROM access_log WHERE case_id=:c
                  AND outcome='allow' AND action LIKE 'execute:%'"""),
                dict(c=case),
            ).all()
        self.assertEqual(
            set(actions),
            {"execute:" + r for r in ["diagnostics", "changes", "critic", "communication"]},
        )
