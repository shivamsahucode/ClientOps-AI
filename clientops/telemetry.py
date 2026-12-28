"""Application OTLP/HTTP ingestion. Never persist raw request bodies or arbitrary attributes."""

import base64
import hashlib
import json
import math
import re
import secrets
import zlib
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response
from google.protobuf.json_format import ParseDict, ParseError
from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from .applications import Environment, lock, record

LIMIT = 1024 * 1024
TYPES = {
    "logs": ExportLogsServiceRequest,
    "traces": ExportTraceServiceRequest,
    "metrics": ExportMetricsServiceRequest,
}
TOKEN = re.compile(
    r"Bearer ((?:org_[a-f0-9]{32}|north)\.([a-f0-9]{32})\.(development|staging|production)\.[A-Za-z0-9_-]{43})"
)
DENIED = "Invalid or revoked telemetry key."


def attr(obj, key):
    return next((a.value for a in obj.attributes if a.key == key), None)


def hex_id(value, size):
    if not value:
        return None
    if len(value) != size or not any(value):
        raise ValueError
    return value.hex()


def normalize_ids(obj):
    if isinstance(obj, list):
        for item in obj:
            normalize_ids(item)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("traceId", "spanId", "parentSpanId"):
                obj[k] = base64.b64encode(bytes.fromhex(v)).decode()
            else:
                normalize_ids(v)


def pool_evidence(resource, span, info):
    # Only retain bounded measurements and known categories, never exception text.
    operation = attr(span, "clientops.operation")
    if operation and operation.string_value in ("checkout", "payment"):
        info["operation"] = operation.string_value
    revision = attr(resource, "vcs.ref.head.revision")
    if revision and re.fullmatch("[a-f0-9]{40}", revision.string_value):
        info["commit"] = revision.string_value
    deployed = attr(resource, "clientops.deployed_ns")
    if deployed and deployed.int_value > 0:
        info["deployed_ns"] = deployed.int_value
    error = attr(span, "error.type")
    if not error or error.string_value != "db.connection.timeout":
        return
    info["db_timeout"] = True
    for source, key in (
        (span, "pool_in_use"),
        (span, "pool_limit"),
        (resource, "previous_pool_limit"),
    ):
        value = attr(source, "clientops." + key)
        if (
            value
            and value.WhichOneof("value") == "int_value"
            and (value.int_value > 0 or (key == "pool_in_use" and value.int_value == 0))
        ):
            info[key] = value.int_value


def contract_evidence(span, info):
    """Retain bounded, unambiguous numeric contract signals, never response bodies."""
    fields = ["contract.kind", "contract.expected", "contract.actual"]
    values = {}
    for item in span.attributes:
        if item.key in fields:
            if item.key in values:
                return
            values[item.key] = item.value
    if set(values) != set(fields):
        return
    kind = values[fields[0]].string_value
    expected, actual = (values[key].int_value for key in fields[1:])
    if kind not in {"session_seconds", "stock_delta", "timeout_ms"}:
        return
    if all(values[k].WhichOneof("value") == "int_value" for k in fields[1:]) and (
        0 <= actual <= 1000000 and 0 < expected <= 1000000 and expected != actual
    ):
        info["contract"] = dict(kind=kind, expected=expected, actual=actual)


def samples(batch, signal):
    for group in getattr(batch, "resource_" + ("spans" if signal == "traces" else signal)):
        name = attr(group.resource, "service.name")
        if not name or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", name.string_value):
            raise ValueError
        service = name.string_value
        if signal == "metrics":
            for scope in group.scope_metrics:
                for metric in scope.metrics:
                    kind = metric.WhichOneof("data")
                    if not kind or not re.fullmatch(
                        r"[a-zA-Z][a-zA-Z0-9_.\-/]{0,127}", metric.name
                    ):
                        raise ValueError
                    for point in getattr(metric, kind).data_points:
                        info = dict(name=metric.name, kind=kind, time_ns=str(point.time_unix_nano))
                        if kind in ("gauge", "sum"):
                            value = getattr(point, point.WhichOneof("value"))
                            if not math.isfinite(value):
                                raise ValueError
                            info["value"] = value
                        else:
                            info["count"] = point.count
                            if math.isfinite(point.sum):
                                info["sum"] = point.sum
                        yield service, None, False, info
        elif signal == "logs":
            for scope in group.scope_logs:
                for log in scope.log_records:
                    level = log.severity_number
                    severity = (
                        ("unspecified", "trace", "debug", "info", "warn", "error", "fatal")[
                            (level + 3) // 4
                        ]
                        if 0 <= level <= 24
                        else "unspecified"
                    )
                    yield (
                        service,
                        hex_id(log.trace_id, 16),
                        level >= 17,
                        dict(
                            severity=severity,
                            span=hex_id(log.span_id, 8),
                            time_ns=str(log.time_unix_nano),
                        ),
                    )
        else:
            for scope in group.scope_spans:
                for span in scope.spans:
                    trace = hex_id(span.trace_id, 16)
                    sid = hex_id(span.span_id, 8)
                    if not trace or not sid or span.end_time_unix_nano < span.start_time_unix_nano:
                        raise ValueError
                    info = dict(
                        span=sid,
                        parent=hex_id(span.parent_span_id, 8),
                        time_ns=str(span.start_time_unix_nano),
                        duration_ms=round(
                            (span.end_time_unix_nano - span.start_time_unix_nano) / 1e6, 3
                        ),
                    )
                    pool_evidence(group.resource, span, info)
                    code = attr(span, "http.response.status_code") or attr(span, "http.status_code")
                    if code and 100 <= code.int_value <= 599:
                        info["http"] = code.int_value
                    method = attr(span, "http.request.method") or attr(span, "http.method")
                    if method and method.string_value in {
                        "GET",
                        "POST",
                        "PUT",
                        "DELETE",
                        "PATCH",
                        "OPTIONS",
                        "HEAD",
                    }:
                        info["method"] = method.string_value
                    info["exception"] = any(e.name == "exception" for e in span.events)
                    failed = (
                        info.get("db_timeout", False)
                        or span.status.code == 2
                        or info.get("http", 0) >= 500
                        or info["exception"]
                    )
                    if failed:
                        contract_evidence(span, info)
                    yield service, trace, failed, info


def decode(raw, signal, mime, encoding):
    try:
        if encoding == "gzip":
            stream = zlib.decompressobj(31)
            raw = stream.decompress(raw, LIMIT + 1)
            if len(raw) > LIMIT:
                raise HTTPException(413, "Batch too large.")
            if not stream.eof or stream.unused_data:
                raise ValueError
        batch = TYPES[signal]()
        if mime == "application/json":
            data = json.loads(raw)
            normalize_ids(data)
            ParseDict(data, batch)
        else:
            batch.ParseFromString(raw)
        rows = []
        for row in samples(batch, signal):
            if len(rows) >= 1000:
                raise HTTPException(413, "Split batches into at most 1000 observations.")
            rows.append(row)
        return rows
    except (
        ValueError,
        TypeError,
        AttributeError,
        DecodeError,
        ParseError,
        RecursionError,
        zlib.error,
        OverflowError,
    ):
        raise HTTPException(400, "Invalid OTLP payload or service name.") from None


def authenticate(db, args):
    digest = db.scalar(
        text("""SELECT digest FROM telemetry_keys WHERE tenant=:t
        AND application_id=:a AND environment=:e FOR SHARE"""),
        args,
    )
    if not digest or not secrets.compare_digest(bytes(digest), args["digest"]):
        raise HTTPException(401, DENIED)


def ingest(store, args, raw, signal, mime, encoding):
    with store.connection(args["t"]) as db:
        authenticate(db, args)
    rows = decode(raw, signal, mime, encoding)
    if not rows:
        return
    with store.connection(args["t"]) as db:
        lock(db, args)
        authenticate(db, args)
        ids = {
            r.name.lower(): r.id
            for r in db.execute(
                text("""SELECT id,name FROM services
            WHERE tenant=:t AND application_id=:a AND environment=:e"""),
                args,
            )
        }
        groups = {}
        for name, trace, failed, detail in rows:
            if name.lower() not in ids:
                if len(ids) >= 100:
                    raise HTTPException(409, "Automatic discovery limit reached.")
                ids[name.lower()] = db.scalar(
                    text("""INSERT INTO services
                    (tenant,application_id,environment,name,repositories,monitoring,dependencies)
                    VALUES(:t,:a,:e,:name,'{}','{}','{}') RETURNING id"""),
                    dict(**args, name=name),
                )
            sid = ids[name.lower()]
            groups.setdefault(sid, []).append(
                dict(
                    t=args["t"],
                    s=sid,
                    kind=signal,
                    trace=trace,
                    failed=failed,
                    detail=json.dumps(detail),
                )
            )
        from .alerts import telemetry_alerts

        telemetry_alerts(db, store, args, rows)
        for sid, items in groups.items():
            db.execute(
                text("""INSERT INTO telemetry_samples(tenant,service_id,signal,trace_id,failed,detail)
                VALUES(:t,:s,:kind,:trace,:failed,CAST(:detail AS jsonb))"""),
                items,
            )
            db.execute(
                text("""DELETE FROM telemetry_samples WHERE tenant=:t AND service_id=:s
                AND seq <= (SELECT seq FROM telemetry_samples WHERE tenant=:t AND service_id=:s ORDER BY seq DESC OFFSET 5000 LIMIT 1)"""),
                dict(t=args["t"], s=sid),
            )


def register_telemetry(app, identity, store):
    prefix = "/applications/{app_id}/telemetry/{environment}"

    @app.post(prefix + "/{operation}")
    def telemetry_key(
        request: Request,
        app_id: UUID,
        environment: Environment,
        operation: Literal["rotate", "revoke"],
        response: Response,
        tenant: Annotated[str, Depends(identity)],
    ):
        args = dict(t=tenant, a=app_id, e=environment)
        response.headers["Cache-Control"] = "no-store"
        with store.connection(tenant) as db:
            lock(db, args)
            record(db, request, tenant, "telemetry_" + operation + "_" + environment, app_id)
            if operation == "revoke":
                db.execute(
                    text(
                        "DELETE FROM telemetry_keys WHERE tenant=:t AND application_id=:a AND environment=:e"
                    ),
                    args,
                )
                return {"revoked": True}
            token = f"{tenant}.{app_id.hex}.{environment}.{secrets.token_urlsafe(32)}"
            db.execute(
                text("""INSERT INTO telemetry_keys(tenant,application_id,environment,digest)
                VALUES(:t,:a,:e,:digest) ON CONFLICT(tenant,application_id,environment)
                DO UPDATE SET digest=:digest,issued_at=now()"""),
                dict(**args, digest=hashlib.sha256(token.encode()).digest()),
            )
            return {"token": token}

    @app.post("/v1/{signal}")
    async def export(request: Request, signal: Literal["logs", "metrics", "traces"]):
        match = TOKEN.fullmatch(request.headers.get("authorization", ""))
        if not match:
            raise HTTPException(401, DENIED)
        token = match[1]
        args = dict(
            t=token.split(".")[0],
            a=UUID(match[2]),
            e=match[3],
            digest=hashlib.sha256(token.encode()).digest(),
        )
        mime = request.headers.get("content-type", "").split(";")[0].strip()
        encoding = request.headers.get("content-encoding", "identity")
        if mime not in ("application/json", "application/x-protobuf") or encoding not in (
            "identity",
            "gzip",
        ):
            raise HTTPException(415, "Use OTLP/HTTP JSON or protobuf.")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > LIMIT:
                raise HTTPException(413, "Batch too large.")
            raw.extend(chunk)
        await run_in_threadpool(ingest, store, args, bytes(raw), signal, mime, encoding)
        return Response(b"{}" if mime == "application/json" else b"", media_type=mime)

    @app.get(prefix)
    def telemetry_feed(
        app_id: UUID,
        environment: Environment,
        tenant: Annotated[str, Depends(identity)],
        trace: str | None = None,
        signal: Literal["logs", "metrics", "traces"] | None = None,
    ):
        if trace and not re.fullmatch("[a-f0-9]{32}", trace):
            raise HTTPException(422, "Invalid trace ID.")
        args = dict(t=tenant, a=app_id, e=environment, trace=trace, signal=signal)
        with store.connection(tenant) as db:
            if not db.scalar(text("SELECT id FROM applications WHERE tenant=:t AND id=:a"), args):
                raise HTTPException(404, "Application not found.")
            issued = db.scalar(
                text(
                    "SELECT issued_at FROM telemetry_keys WHERE tenant=:t AND application_id=:a AND environment=:e"
                ),
                args,
            )
            scope = """ FROM telemetry_samples x JOIN services s ON s.tenant=x.tenant AND s.id=x.service_id
                WHERE s.tenant=:t AND s.application_id=:a AND s.environment=:e """
            summary = db.execute(
                text(
                    """SELECT signal,count(*) AS total,count(*) FILTER(WHERE failed) AS errors,
                max(received_at) AS latest"""
                    + scope
                    + " GROUP BY signal"
                ),
                args,
            ).mappings()
            rows = db.execute(
                text(
                    """SELECT s.name AS service,x.signal,x.trace_id,x.failed,x.detail,x.received_at"""
                    + scope
                    + (" AND x.signal=:signal" if signal else "")
                    + (
                        " AND x.trace_id=:trace ORDER BY x.detail->>'time_ns',seq LIMIT 200"
                        if trace
                        else " ORDER BY received_at DESC,seq DESC LIMIT 50"
                    )
                ),
                args,
            ).mappings()
            return dict(
                issued_at=issued, summary=[dict(r) for r in summary], rows=[dict(r) for r in rows]
            )
