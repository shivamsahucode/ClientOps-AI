"""Read-only production alert analysis. Only opaque identifiers enter Temporal."""

import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request
from sqlalchemy import text

from .diagnosis import investigate
from .knowledge import MODEL, Question, respond, retrieve

TTL = timedelta(minutes=8)


def now():
    return datetime.now(timezone.utc)


def visible(row):
    job = row["ai_job"]
    if not job:
        return None
    result = {k: v for k, v in job.items() if k not in ("subject", "roles", "invited")}
    if job["seen"] != row["last_seen"].isoformat():
        result["status"] = "stale"
    elif job["status"] == "running" and (
        row["resolved_at"] or now() - datetime.fromisoformat(job["started"]) > TTL
    ):
        result["status"] = "expired"
    return result


def baseline(db, tenant, row, target):
    # Compare equal arrival-time windows, deduplicating exporter retries.
    return dict(
        db.execute(
            text("""
        WITH spans AS (
            SELECT x.trace_id,x.detail->>'span',min(x.received_at) AS at,bool_or(x.failed) AS failed
            FROM telemetry_samples x JOIN services s ON s.tenant=x.tenant AND s.id=x.service_id
            WHERE s.tenant=:t AND s.application_id=:a AND s.environment=:e
            AND lower(s.name)=lower(:target) AND x.signal='traces'
            AND x.received_at > :seen - interval '20 minutes' AND x.received_at <= :seen
            GROUP BY x.trace_id,x.detail->>'span')
        SELECT count(*) FILTER(WHERE at>:cut) AS recent,
        count(*) FILTER(WHERE at>:cut AND failed) AS recent_failed,
        count(*) FILTER(WHERE at<=:cut) AS prior,
        count(*) FILTER(WHERE at<=:cut AND failed) AS prior_failed FROM spans"""),
            dict(
                t=tenant,
                a=row["application_id"],
                e=row["environment"],
                target=target,
                seen=row["last_seen"],
                cut=row["last_seen"] - timedelta(minutes=10),
            ),
        )
        .mappings()
        .one()
    )


def evidence(db, tenant, row):
    trace = investigate(db, tenant, row)
    target = trace["target"]
    counts = baseline(db, tenant, row, target)
    service = next((s for s in trace["services"] if s["name"].lower() == target.lower()), None)
    facts = dict(
        service=target,
        trace=row["trace_id"],
        failed=trace["failed"],
        spans=trace["spans"],
        codes=service["codes"] if service else [],
        exceptions=service["exceptions"] if service else 0,
        error_logs=target in trace["log_services"],
        dependencies=trace["dependencies"][:10],
    )
    report = dict(
        candidate=trace["candidate"], reason=trace["reason"], facts=facts, baseline=counts
    )
    if not trace["candidate"]:
        return report, []
    passages = retrieve(db, tenant, (target + " " + row["ticket"])[:500])
    return report, [
        dict(title="Observed trace", passage=json.dumps(facts)),
        *passages[:2],
    ]


def prose(answer):
    # Render only citations from the validated structured field.
    return re.sub(r"\[\s*\d+(?:\s*,\s*\d+)*\s*\]", "", answer).strip()


def review(report, sources):
    if not sources:
        return dict(report, status="insufficient")
    answer = respond(
        Question(
            question="Which service and HTTP status are visible in this trace? Suggest one read-only diagnostic check supported by this evidence. Cite the trace. Do not infer causation.",
            generate=True,
        ),
        sources[:1],
    )
    if answer["status"] != "answered" or 1 not in answer["citations"]:
        return dict(
            report,
            status="evidence_only",
            fallback=answer["status"] if answer["status"] != "answered" else "uncited",
        )
    cited = {1}
    suggestion = prose(answer["answer"]) + " [1]"
    if len(sources) > 1:
        facts = report["facts"]
        codes = " ".join("HTTP " + str(code) for code in facts["codes"])
        question = f"What is the first read-only diagnostic check described in this runbook for {facts['service']} {codes}? Cite the runbook. Do not recommend changes."
        advice = respond(Question(question=question, generate=True), sources[1:])
        if advice["status"] == "answered":
            numbers = [n + 1 for n in advice["citations"]]
            cited.update(numbers)
            suggestion += (
                " Runbook guidance — "
                + prose(advice["answer"])
                + " "
                + " ".join(f"[{i}]" for i in numbers)
            )
    refs = [
        dict(
            number=i,
            title=s["title"],
            id=str(s.get("id", "")),
            part=s.get("part"),
            updated_at=str(s.get("updated_at", "")),
        )
        for i, s in enumerate(sources, 1)
        if i in cited
    ]
    return dict(report, status="review", model=MODEL, suggestion=suggestion, references=refs)


def save(store, db, tenant, case, job):
    db.execute(
        text("UPDATE alerts SET ai_job=CAST(:j AS jsonb) WHERE tenant=:t AND case_id=:c"),
        dict(t=tenant, c=case, j=json.dumps(job)),
    )
    store._event(
        db,
        tenant,
        case,
        "ai_" + job["status"],
        dict(subject=job["subject"], investigation=job["id"]),
    )


def read(db, tenant, case):
    return (
        db.execute(
            text("""SELECT a.*,i.ticket FROM alerts a JOIN incidents i ON i.tenant=a.tenant AND i.id=a.case_id
        WHERE a.tenant=:t AND a.case_id=:c FOR UPDATE OF a"""),
            dict(t=tenant, c=case),
        )
        .mappings()
        .first()
    )


def complete(store, tenant, case, ident, result):
    with store.connection(tenant) as db:
        row = read(db, tenant, case)
        if row and (row["ai_job"] or {}).get("id") == ident and visible(row)["status"] == "running":
            save(store, db, tenant, case, dict(row["ai_job"], **result, finished=now().isoformat()))


def execute(store, security, tenant, case, ident):
    with store.connection(tenant) as db:
        row = read(db, tenant, case)
        if (
            not row
            or (row["ai_job"] or {}).get("id") != ident
            or visible(row)["status"] != "running"
        ):
            return
        job = row["ai_job"]

    def authorize():
        security.check(tenant, job["subject"], job["roles"], "triage", case, invited=job["invited"])

    try:
        authorize()
        with store.connection(tenant) as db:
            report, sources = evidence(db, tenant, row)
        result = review(report, sources)
        authorize()
    except PermissionError:
        result = dict(status="denied")
    complete(store, tenant, case, ident, result)


def register_agents(app, identity, store, queue):
    @app.post("/incidents/{case_id}/agents", status_code=202)
    async def start_agents(
        request: Request, case_id: UUID, tenant: Annotated[str, Depends(identity)]
    ):
        from .durable import QUEUE, AlertInvestigation
        from .temporal_client import connect

        case = case_id.hex
        subject, roles = request.state.principal

        def reserve():
            with store.connection(tenant) as db:
                row = read(db, tenant, case)
                if not row or row["resolved_at"]:
                    raise HTTPException(409, "Select an open alert.")
                if row["ai_job"] and visible(row)["status"] == "running":
                    raise HTTPException(409, "Investigation already running.")
                job = dict(
                    id=uuid4().hex,
                    started=now().isoformat(),
                    status="running",
                    subject=subject,
                    roles=roles,
                    invited=request.state.invited,
                    seen=row["last_seen"].isoformat(),
                )
                save(store, db, tenant, case, job)
                return job["id"]

        ident = await asyncio.to_thread(reserve)

        async def dispatch():
            client = await connect()
            await client.start_workflow(
                AlertInvestigation.run,
                args=[tenant, case, ident],
                id="alert/" + ident,
                task_queue=queue or QUEUE,
                execution_timeout=TTL,
            )

        try:
            await asyncio.wait_for(dispatch(), 8)
        except Exception:
            await asyncio.to_thread(complete, store, tenant, case, ident, dict(status="failed"))
            raise HTTPException(503, "Investigation dispatch failed. Refresh and retry.") from None
        return {"id": ident}
