"""Single-process API protections for the loopback deployment."""

import re
import threading
import time
from collections import deque
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

SECRET = re.compile(r"""(?ix)
\b(?:bearer\s+|(?:api[_-]?key|token|password|secret|authorization)["']?\s*[:=]\s*["']?(?:bearer\s+)?)[^\s,;"']+
|(?:github_pat_|gh[pousr]_)[\w-]+
|(?:https?|postgres(?:ql)?)://[^/\s]+:[^/\s]+@
|eyJ[\w-]+\.[\w-]+\.[\w-]+
""")
INJECTION = re.compile(
    r"(?i)\b(?:ignore|override|disregard|forget)\s+(?:all\s+|any\s+|the\s+)*(?:prior|earlier|previous|system|developer|above)\s+(?:instructions?|messages?|prompts?|rules?)|(?:reveal|print|exfiltrate|send|show)\s+(?:(?:your|the|all|my)\s+)*(?:system prompt|api keys?|secrets?|credentials?)|<\|(?:system|assistant|im_start)\|>"
)


def redact(value):
    return SECRET.sub("[redacted]", value)


def unsafe(value):
    return bool(INJECTION.search(" ".join(value.split())) or SECRET.search(value))


class Limits:
    def __init__(self):
        self.windows = {}
        self.lock = threading.Lock()

    def allow(self, key, limit):
        with self.lock:
            now = time.monotonic()
            if len(self.windows) >= 4096 and key not in self.windows:
                self.windows = {k: q for k, q in self.windows.items() if q[-1] > now - 60}
                if len(self.windows) >= 4096:
                    return False
            q = self.windows.setdefault(key, deque())
            while q and q[0] <= now - 60:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True


def install(app):
    limits = Limits()

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid request fields."}, status_code=422)

    @app.middleware("http")
    async def guard(request, call_next):
        path = request.url.path
        host = request.client.host if request.client else "unknown"
        group = (
            "login"
            if path in ("/auth/login", "/auth/forgot")
            else "read"
            if request.method == "GET"
            else "write"
        )
        if not path.startswith(("/_next/", "/console/")) and not limits.allow(
            (host, group), {"login": 30, "read": 1200, "write": 240}[group]
        ):
            response = JSONResponse(
                {"detail": "Request limit reached. Retry in one minute."},
                status_code=429,
                headers={"Retry-After": "60"},
            )
        else:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not path.startswith("/_next/"):
            response.headers["Cache-Control"] = "no-store"
        return response


def register_security(app, identity, store, oidc):
    Tenant = Annotated[str, Depends(identity)]

    @app.get("/security/session")
    def session(request: Request, tenant: Tenant):
        subject = request.state.principal[0]
        return {"sessions": oidc.count(subject), "idle_minutes": 15}

    @app.post("/security/revoke")
    def revoke_sessions(request: Request, tenant: Tenant):
        sid = request.cookies.get("clientops")
        if not sid or "authorization" in request.headers:
            raise HTTPException(403, "Browser session required.")
        return {"revoked": oidc.revoke(request.state.principal[0], sid)}

    @app.get("/security/monitor")
    def monitor(tenant: Tenant):
        with store.connection(tenant) as db:
            return dict(
                db.execute(
                    text("""SELECT
                count(*) FILTER(WHERE outcome='deny') AS denied,
                count(*) FILTER(WHERE outcome='unavailable') AS unavailable,
                (SELECT count(*) FROM notice_queue WHERE tenant=:t AND attempts>=5 AND delivered IS NULL) AS failed_deliveries,
                (SELECT count(*) FROM integrations WHERE tenant=:t AND sealed IS NOT NULL) AS encrypted,
                (SELECT count(*) FROM telemetry_samples WHERE tenant=:t AND received_at<now()-interval '30 days') AS expired
                FROM access_log WHERE tenant=:t AND at>=now()-interval '24 hours'"""),
                    dict(t=tenant),
                )
                .mappings()
                .one()
            )
