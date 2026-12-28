"""Tenant-local human labels, retrieval and optional loopback replay."""

import hashlib
import inspect
import json
import re
from typing import Annotated, Literal, get_args
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import Field
from sqlalchemy import text

from . import evaluation
from .alerts import SELECT
from .diagnosis import investigate
from .models import Evidence, Strict, Verdict

PROMPT = (
    "diagnosis-"
    + hashlib.sha256(inspect.getsource(evaluation.model_prompt).encode()).hexdigest()[:12]
)
LATEST = """SELECT DISTINCT ON (case_id) * FROM incident_feedback WHERE tenant=:t ORDER BY case_id,at DESC,id DESC"""


class Label(Strict):
    version: str
    correct: bool
    correction: str = Field(default="", max_length=180)
    explanation: str = Field(min_length=3, max_length=600)
    solution: str = Field(default="", max_length=600)
    reference: str = Field(default="", pattern=r"^[A-Za-z0-9_-]{0,48}$")
    reused: UUID | None = None


def validate(label, snap):
    expected = snap["prediction"] if label.correct else label.correction.strip()
    if (
        not expected
        or (not label.correct and expected.casefold() == snap["prediction"].casefold())
        or (snap["kind"] == "workflow" and expected not in get_args(Verdict))
        or len(label.explanation.strip()) < 3
        or bool(label.solution.strip()) != bool(label.reference)
        or (label.reused and not label.reference)
    ):
        raise HTTPException(
            422,
            "Check the correction and explanation. Reusable solutions require a retest record ID.",
        )
    if re.search(
        r"(?i)(bearer\s+|(?:password|token|secret|api[_-]?key)\s*[:=]|gh[pousr]_|github_pat_)",
        " ".join([expected, label.explanation, label.solution, label.reference]),
    ):
        raise HTTPException(422, "Remove credentials before saving feedback.")
    return expected


def snapshot(db, tenant, case):
    args = dict(t=tenant, c=case)
    row = db.execute(
        text("SELECT scenario,ticket,status,result FROM incidents WHERE tenant=:t AND id=:c"), args
    ).one()
    terms = sorted(
        set(re.findall(r"[a-z]{4,}", row.ticket.lower()))
        - {"with", "from", "this", "that", "when", "after", "cannot", "have"}
    )[:30]
    if row.scenario == "alert":
        alert = db.execute(text("SELECT " + SELECT + " AND a.case_id=:c"), args).mappings().one()
        report = investigate(db, tenant, alert)
        hypotheses = report["analysis"]["hypotheses"]
        prediction = (report.get("root_cause") or {}).get("probable") or (
            hypotheses[0]["title"] if hypotheses else None
        )
        return dict(
            kind="alert",
            scope=str(alert["application_id"]) + "/" + alert["environment"],
            terms=terms,
            signals=[alert["service"]],
            prediction=prediction,
            seen=alert["last_seen"].isoformat(),
        )
    result = row.result if row.status == "reviewed" else None
    return dict(
        kind="workflow",
        scope="live" if row.scenario.startswith("live:") else "synthetic",
        terms=terms,
        signals=[e["signal"] for e in result["evidence"]] if result else [],
        prediction=result["review"]["verdict"] if result else None,
        baseline=result["baseline"]["verdict"] if result else None,
    )


def similarity(a, b):
    if (a["kind"], a["scope"]) != (b["kind"], b["scope"]):
        return 0

    def overlap(field):
        x, y = set(a[field]), set(b[field])
        return len(x & y) / max(len(x | y), 1)

    evidence = overlap("signals")
    words = overlap("terms")
    if evidence < 0.5 and (words < 0.4 or len(set(a["terms"]) & set(b["terms"])) < 2):
        return 0
    return round(70 * evidence + 30 * words)


def memory(db, t, c):
    snap = snapshot(db, t, c)
    rows = db.execute(
        text("SELECT * FROM (" + LATEST + ") f ORDER BY at DESC"), dict(t=t)
    ).mappings()
    current = None
    matches = []
    for row in rows:
        if row["case_id"] == c:
            current = row
            continue
        score = similarity(snap, row["snapshot"])
        if score:
            matches.append(
                dict(
                    id=row["id"],
                    case=row["case_id"],
                    score=score,
                    expected=row["expected"],
                    solution=row["solution"],
                    reference=row["reference"],
                    explanation=row["explanation"],
                )
            )
    matches.sort(key=lambda x: x["score"], reverse=True)
    version = hashlib.sha256(
        json.dumps([snap, str(current["id"]) if current else ""], sort_keys=True).encode()
    ).hexdigest()
    return dict(
        snapshot=snap,
        version=version,
        matches=matches[:5],
        current=dict(current) if current else None,
    )


def replay(signals, name=evaluation.MODEL):
    rows = [
        Evidence(id=f"sample:obs:{i}", source="obs", signal=s, detail="")
        for i, s in enumerate(signals)
    ]
    try:
        with httpx.Client(base_url=evaluation.OLLAMA, trust_env=False, timeout=90) as client:
            tags = client.get("/api/tags").raise_for_status().json()["models"]
            model = next(
                m
                for m in tags
                if m["name"] == name and not m.get("remote_host") and not m.get("remote_model")
            )
            prediction, _, _ = evaluation.infer(client, rows, name)
            return name + "@" + model["digest"][:12], prediction.verdict
    except (httpx.HTTPError, KeyError, TypeError, ValueError, StopIteration, AttributeError):
        raise HTTPException(503, "Local model unavailable. Saved labels are unchanged.") from None


def register_learning(app, identity, store):
    prefix = "/incidents/{case_id}/learning"

    @app.get(prefix)
    def learning(case_id: UUID, tenant: Annotated[str, Depends(identity)]):
        with store.connection(tenant) as db:
            return memory(db, tenant, case_id.hex)

    @app.post(prefix)
    def give_feedback(
        case_id: UUID, request: Request, data: Label, tenant: Annotated[str, Depends(identity)]
    ):
        case = case_id.hex
        with store.connection(tenant) as db:
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                dict(key=tenant + case),
            )
            state = memory(db, tenant, case)
            snap = state["snapshot"]
            if not snap["prediction"] or state["version"] != data.version:
                raise HTTPException(409, "Diagnosis or feedback changed. Refresh the incident.")
            expected = validate(data, snap)
            if data.reused and not any(
                m["id"] == data.reused and m["reference"] for m in state["matches"]
            ):
                raise HTTPException(409, "The referenced solution is no longer available.")
            ident = db.scalar(
                text("""INSERT INTO incident_feedback(tenant,case_id,subject,snapshot,expected,explanation,solution,reference,reused)
             VALUES(:t,:c,:s,:snap,:expected,:explanation,:solution,:reference,:reused) RETURNING id"""),
                dict(
                    t=tenant,
                    c=case,
                    s=request.state.principal[0],
                    snap=Jsonb(snap),
                    expected=expected,
                    explanation=data.explanation.strip(),
                    solution=data.solution.strip(),
                    reference=data.reference,
                    reused=data.reused,
                ),
            )
            store._event(
                db,
                tenant,
                case,
                "diagnosis_feedback",
                dict(
                    feedback=str(ident),
                    correct=data.correct,
                    reused=str(data.reused) if data.reused else None,
                ),
            )
            return dict(id=ident)

    @app.get("/dashboard/learning")
    def learning_dataset(tenant: Annotated[str, Depends(identity)]):
        with store.connection(tenant) as db:
            args = dict(t=tenant)
            patches = db.execute(
                text("""SELECT decision,count(*) AS total FROM (
            SELECT decision::text FROM approvals WHERE tenant=:t AND binding IS NOT NULL
            UNION ALL SELECT decision->>'decision' FROM fix_reviews WHERE tenant=:t AND decision IS NOT NULL
            ) p WHERE decision IN ('approved','rejected','revision_requested','escalated') GROUP BY decision"""),
                args,
            )
            rows = db.execute(
                text(
                    """SELECT f.id,f.case_id,f.snapshot->>'kind' AS kind,f.snapshot->'signals' AS signals,
                f.snapshot->>'baseline' AS baseline,f.snapshot->>'prediction' AS prediction,f.expected,
                coalesce((SELECT jsonb_agg(jsonb_build_object('model',model,'prompt',prompt,'prediction',prediction) ORDER BY at DESC)
                FROM feedback_scores s WHERE s.tenant=f.tenant AND s.feedback=f.id),'[]') AS scores
                FROM ("""
                    + LATEST
                    + ") f ORDER BY at DESC"
                ),
                args,
            ).mappings()
            return dict(
                rows=[dict(r) for r in rows],
                patches={r.decision: r.total for r in patches},
                prompt=PROMPT,
            )

    @app.post("/dashboard/learning/{feedback_id}")
    def compare_label(
        feedback_id: UUID,
        tenant: Annotated[str, Depends(identity)],
        name: Literal["llama3.2:latest", "qwen3.5:9b"] = "llama3.2:latest",
    ):
        args = dict(t=tenant, f=feedback_id)
        with store.connection(tenant) as db:
            snap = db.scalar(text("SELECT snapshot FROM (" + LATEST + ") f WHERE id=:f"), args)
        if not snap or snap["kind"] != "workflow":
            raise HTTPException(409, "Select a current workflow label.")
        model, prediction = replay(snap["signals"], name)
        with store.connection(tenant) as db:
            db.execute(
                text("""INSERT INTO feedback_scores(tenant,feedback,model,prompt,prediction)
             VALUES(:t,:f,:model,:prompt,:prediction) ON CONFLICT DO NOTHING"""),
                dict(args, model=model, prompt=PROMPT, prediction=prediction),
            )
        return dict(ok=True)
