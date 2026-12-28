"""Normalize inbound events without trusting a payload to select its tenant or target."""

import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime
from email import policy
from email.parser import BytesParser
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Query, Request, Response
from pydantic import Field, ValidationError
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from .alert_agents import visible
from .applications import Environment, lock, record
from .diagnosis import investigate
from .integrations import crypt
from .models import Strict
from .workspaces import Name

Source = Literal["webhook", "alertmanager", "github", "email"]
Severity = Literal["critical", "high", "medium", "low"]
SLA = {"critical": 15, "high": 60, "medium": 240, "low": 1440}


class Ticket(Strict):
    trace_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    title: Annotated[str, Field(min_length=1, max_length=240)]
    service: str = Field(default="support", pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")
    severity: Severity = "medium"
    event_id: str = Field(min_length=1, max_length=200)


class Triage(Strict):
    action: Literal["assign", "acknowledge", "resolve"]
    team: Name | None = None


def clean(value):
    from .hardening import redact

    if not isinstance(value, str) or not value.strip():
        raise ValueError
    value = redact(value)
    value = " ".join(value.replace("\x00", "").split())
    value = re.sub(
        r"(?i)\b(bearer|password|secret|token|api[_-]?key)\s*[:= ]\s*\S+", r"\1 [redacted]", value
    )
    value = re.sub(r"\S+@\S+", "[email]", value)
    return value[:240] or "Incoming alert"


def receive(
    db, store, args, source, key, title, service, severity, *, trace=None, count=1, clear=False
):
    # Every intake path holds the parent application lock for the transaction.
    params = dict(
        t=args["t"],
        a=args["a"],
        e=args["e"],
        source=source,
        f=hashlib.sha256(key.encode()).hexdigest(),
        n=count,
        trace=trace,
    )
    previous = db.execute(
        text("""SELECT case_id,resolved_at,last_seen>now()-interval '15 minutes' AS recent
        FROM alerts WHERE tenant=:t AND application_id=:a AND environment=:e AND source=:source
        AND fingerprint=:f ORDER BY last_seen DESC LIMIT 1 FOR UPDATE"""),
        params,
    ).first()
    if clear:
        if previous and previous.resolved_at is None:
            db.execute(
                text("UPDATE alerts SET resolved_at=now() WHERE tenant=:t AND case_id=:c"),
                dict(t=args["t"], c=previous.case_id),
            )
            db.execute(
                text("UPDATE incidents SET status='resolved' WHERE tenant=:t AND id=:c"),
                dict(t=args["t"], c=previous.case_id),
            )
            store._event(db, args["t"], previous.case_id, "source_resolved", {"source": source})
        return previous.case_id if previous else None
    if previous and (source != "telemetry" or previous.recent and not previous.resolved_at):
        if source == "telemetry":
            db.execute(
                text("""UPDATE alerts SET occurrences=occurrences+:n,last_seen=now(),trace_id=coalesce(:trace,trace_id)
                WHERE tenant=:t AND case_id=:c"""),
                dict(**params, c=previous.case_id),
            )
        return previous.case_id
    case = uuid4().hex
    team = "Support" if source in ("email", "support") else "Engineering"
    params.update(
        c=case,
        title=clean(title),
        service=clean(service)[:80],
        severity=severity,
        team=team,
        minutes=SLA[severity],
    )
    db.execute(
        text("""INSERT INTO incidents(tenant,id,ticket,scenario,status)
        VALUES(:t,:c,:title,'alert','new')"""),
        params,
    )
    db.execute(
        text("""INSERT INTO alerts(tenant,case_id,application_id,environment,source,service,
        fingerprint,severity,team,due_at,trace_id,occurrences)
        VALUES(:t,:c,:a,:e,:source,:service,:f,:severity,:team,now()+make_interval(mins=>:minutes),:trace,:n)"""),
        params,
    )
    store._event(
        db,
        args["t"],
        case,
        "alert_received",
        dict(
            source=source,
            service=params["service"],
            severity=severity,
            team=team,
            environment=args["e"],
        ),
    )
    return case


def telemetry_alerts(db, store, args, rows):
    grouped = {}
    for name, trace, failed, detail in rows:
        if not failed:
            continue
        reason = (
            "HTTP " + str(detail["http"]) if detail.get("http", 0) >= 500 else "Application error"
        )
        severity = (
            "critical"
            if detail.get("severity") == "fatal"
            else "high"
            if args["e"] == "production"
            else "medium"
        )
        key = (name.lower(), reason, severity)
        count, last = grouped.get(key, (0, None))
        grouped[key] = (count + 1, trace or last)
    for (service, reason, severity), (count, trace) in grouped.items():
        receive(
            db,
            store,
            args,
            "telemetry",
            f"{service}:{reason}:{severity}",
            f"{service} · {reason}",
            service,
            severity,
            trace=trace,
            count=count,
        )


def ticket(db, store, args, source, data):
    return receive(
        db,
        store,
        args,
        source,
        data.event_id,
        data.title,
        data.service,
        data.severity,
        trace=data.trace_id,
    )


def deployment(db, args, data):
    """Record successful GitHub deployments only on registered service associations."""
    status = data["deployment_status"]
    event = data["deployment"]
    if status["state"] != "success" or event["environment"] != args["e"]:
        return
    repo = data["repository"]["full_name"]
    sha = event["sha"]
    at = datetime.fromisoformat(status["created_at"].replace("Z", "+00:00"))
    if not at.tzinfo or not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError
    for sid in db.scalars(
        text("""SELECT id FROM services WHERE tenant=:t AND application_id=:a
        AND environment=:e AND :repo=ANY(repositories)"""),
        dict(**args, repo=repo),
    ):
        detail = json.dumps(
            dict(repository=repo, commit=sha, time_ns=str(int(at.timestamp()) * 10**9))
        )
        params = dict(t=args["t"], sid=sid, detail=detail)
        db.execute(
            text("""INSERT INTO telemetry_samples(tenant,service_id,signal,failed,detail)
            SELECT :t,:sid,'logs',false,CAST(:detail AS jsonb) WHERE NOT EXISTS
            (SELECT 1 FROM telemetry_samples WHERE tenant=:t AND service_id=:sid AND detail=CAST(:detail AS jsonb))"""),
            params,
        )
        db.execute(
            text("""DELETE FROM telemetry_samples WHERE tenant=:t AND service_id=:sid
            AND seq <= (SELECT seq FROM telemetry_samples WHERE tenant=:t AND service_id=:sid ORDER BY seq DESC OFFSET 5000 LIMIT 1)"""),
            params,
        )


def process(store, args, source, headers, body):
    with store.connection(args["t"]) as db:
        lock(db, args)
        raw = db.scalar(
            text("""SELECT sealed FROM alert_channels WHERE tenant=:t AND application_id=:a
            AND environment=:e AND source=:source FOR SHARE"""),
            args,
        )
        if not raw:
            raise HTTPException(401, "Invalid channel.")
        secret = crypt(args["t"], context(args), sealed=raw)["key"]
        if source == "github":
            supplied = headers.get("x-hub-signature-256", "")
            expected = "sha256=" + hmac.new(secret.encode(), body, "sha256").hexdigest()
        else:
            supplied = headers.get("authorization", "")
            expected = "Bearer " + secret
        if not secrets.compare_digest(supplied.encode(), expected.encode()):
            raise HTTPException(401, "Invalid channel.")
        try:
            if source == "email":
                msg = BytesParser(policy=policy.default).parsebytes(body, headersonly=True)
                key = str(msg.get("Message-ID") or hashlib.sha256(body).hexdigest())
                return [
                    receive(
                        db,
                        store,
                        args,
                        source,
                        key,
                        str(msg.get("Subject") or "Support email"),
                        "support",
                        "medium",
                    )
                ]
            data = json.loads(body)
            if source == "webhook":
                return [ticket(db, store, args, source, Ticket.model_validate(data))]
            if source == "github":
                if headers.get("x-github-event") == "deployment_status":
                    deployment(db, args, data)
                    return []
                if headers.get("x-github-event") != "issues" or data["action"] not in (
                    "opened",
                    "closed",
                ):
                    return []
                issue = data["issue"]
                repo = clean(data["repository"]["full_name"])
                return [
                    receive(
                        db,
                        store,
                        args,
                        source,
                        f"{repo}:{int(issue['number'])}",
                        issue["title"],
                        repo,
                        "medium",
                        clear=data["action"] == "closed",
                    )
                ]
            alerts = data["alerts"]
            if not isinstance(alerts, list) or not 1 <= len(alerts) <= 50:
                raise ValueError
            result = []
            for item in alerts:
                labels = item["labels"]
                if item["status"] not in ("firing", "resolved"):
                    raise ValueError
                severity = {"warning": "medium", "info": "low"}.get(
                    labels.get("severity"), labels.get("severity")
                )
                fingerprint = item.get("fingerprint") or json.dumps(labels, sort_keys=True)
                key = fingerprint + ":" + item["startsAt"]
                result.append(
                    receive(
                        db,
                        store,
                        args,
                        source,
                        key,
                        labels["alertname"],
                        labels.get("service", "monitoring"),
                        severity if severity in SLA else "medium",
                        clear=item["status"] == "resolved",
                    )
                )
            return result
        except (
            ValidationError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            RecursionError,
            OverflowError,
        ):
            raise HTTPException(422, "Invalid alert payload.") from None


def context(args):
    return f"alert:{args['a']}:{args['e']}:{args['source']}"


SELECT = """a.case_id,i.ticket,a.application_id,p.name AS application,a.environment,a.service,a.source,
    a.trace_id,a.team,a.severity,a.occurrences,a.last_seen,a.due_at,a.acknowledged_at,a.resolved_at,
    CASE a.severity WHEN 'critical' THEN 'P1' WHEN 'high' THEN 'P2' WHEN 'medium' THEN 'P3' ELSE 'P4' END AS priority,
    coalesce(a.acknowledged_at,a.resolved_at,now())>a.due_at AS overdue
    FROM alerts a JOIN incidents i ON i.tenant=a.tenant AND i.id=a.case_id
    LEFT JOIN applications p ON p.tenant=a.tenant AND p.id=a.application_id WHERE a.tenant=:t """


def register_alerts(app, identity, store):
    prefix = "/applications/{app_id}/alerts/{environment}"

    @app.post(prefix + "/support")
    def support_ticket(
        app_id: UUID,
        environment: Environment,
        data: Ticket,
        tenant: Annotated[str, Depends(identity)],
    ):
        args = dict(t=tenant, a=app_id, e=environment)
        with store.connection(tenant) as db:
            lock(db, args)
            try:
                return {"id": ticket(db, store, args, "support", data)}
            except ValueError:
                raise HTTPException(422, "A title is required.") from None

    @app.post(prefix + "/{source}/{operation}")
    def alert_channel(
        request: Request,
        response: Response,
        app_id: UUID,
        environment: Environment,
        source: Source,
        operation: Literal["rotate", "revoke"],
        tenant: Annotated[str, Depends(identity)],
    ):
        args = dict(t=tenant, a=app_id, e=environment, source=source)
        response.headers["Cache-Control"] = "no-store"
        with store.connection(tenant) as db:
            lock(db, args)
            record(db, request, tenant, f"{source}_{operation}_{environment}", app_id)
            if operation == "revoke":
                db.execute(
                    text(
                        "DELETE FROM alert_channels WHERE tenant=:t AND application_id=:a AND environment=:e AND source=:source"
                    ),
                    args,
                )
                return {"revoked": True}
            key = secrets.token_urlsafe(32)
            db.execute(
                text("""INSERT INTO alert_channels(tenant,application_id,environment,source,sealed)
                VALUES(:t,:a,:e,:source,:secret) ON CONFLICT(tenant,application_id,environment,source)
                DO UPDATE SET sealed=:secret,issued_at=now()"""),
                dict(**args, secret=crypt(tenant, context(args), data={"key": key})),
            )
            return {"key": key}

    @app.post("/hooks/{tenant}/{app_id}/{environment}/{source}")
    async def hook(
        request: Request, tenant: str, app_id: UUID, environment: Environment, source: Source
    ):
        if not re.fullmatch(r"north|org_[a-f0-9]{32}", tenant):
            raise HTTPException(401, "Invalid channel.")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 262144:
                raise HTTPException(413, "Alert payload too large.")
            body.extend(chunk)
        args = dict(t=tenant, a=app_id, e=environment, source=source)
        result = await run_in_threadpool(process, store, args, source, request.headers, bytes(body))
        return {"ids": [i for i in result if i]}

    @app.get("/alerts")
    def inbox(
        tenant: Annotated[str, Depends(identity)],
        resolved: bool = False,
        offset: int = Query(0, ge=0),
    ):
        with store.connection(tenant) as db:
            return [
                dict(r)
                for r in db.execute(
                    text(
                        "SELECT "
                        + SELECT
                        + """ AND (a.resolved_at IS NOT NULL)=:resolved
                ORDER BY priority,a.last_seen DESC,a.case_id LIMIT 51 OFFSET :offset"""
                    ),
                    dict(t=tenant, resolved=resolved, offset=offset),
                ).mappings()
            ]

    @app.get("/incidents/{case_id}/alert")
    def alert_detail(case_id: UUID, tenant: Annotated[str, Depends(identity)]):
        with store.connection(tenant) as db:
            row = (
                db.execute(
                    text("SELECT a.ai_job," + SELECT + " AND a.case_id=:c"),
                    dict(t=tenant, c=case_id.hex),
                )
                .mappings()
                .first()
            )
            if not row:
                raise HTTPException(404, "Alert not found.")
            return dict(row, ai_job=visible(row), investigation=investigate(db, tenant, row))

    @app.post("/incidents/{case_id}/triage")
    def triage(
        request: Request, case_id: UUID, data: Triage, tenant: Annotated[str, Depends(identity)]
    ):
        args = dict(t=tenant, c=case_id.hex)
        with store.connection(tenant) as db:
            row = db.execute(
                text("SELECT * FROM alerts WHERE tenant=:t AND case_id=:c FOR UPDATE"), args
            ).first()
            if not row or row.resolved_at:
                raise HTTPException(409, "No open alert.")
            if data.action == "assign":
                if not data.team:
                    raise HTTPException(422, "Select a team.")
                db.execute(
                    text("UPDATE alerts SET team=:team WHERE tenant=:t AND case_id=:c"),
                    dict(**args, team=data.team),
                )
            elif data.action == "resolve":
                db.execute(
                    text("UPDATE incidents SET status='resolved' WHERE tenant=:t AND id=:c"), args
                )
                db.execute(
                    text("UPDATE alerts SET resolved_at=now() WHERE tenant=:t AND case_id=:c"), args
                )
            else:
                db.execute(
                    text(
                        "UPDATE alerts SET acknowledged_at=coalesce(acknowledged_at,now()) WHERE tenant=:t AND case_id=:c"
                    ),
                    args,
                )
            store._event(
                db,
                tenant,
                case_id.hex,
                "alert_" + data.action,
                dict(subject=request.state.principal[0], team=data.team or row.team),
            )
            return {"ok": True}
