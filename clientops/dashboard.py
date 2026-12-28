"""Tenant-scoped read models for the secured dashboard."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Query, Request
from sqlalchemy import text


def register_dashboard(app, identity, store):
    def query(tenant, sql, **params):
        with store.connection(tenant) as db:
            return [dict(row) for row in db.execute(text(sql), dict(t=tenant, **params)).mappings()]

    @app.get("/dashboard")
    def dashboard(request: Request, tenant: Annotated[str, Depends(identity)]):
        roles = request.state.principal[1]
        totals = query(
            tenant, "SELECT status,count(*) AS n FROM incidents WHERE tenant=:t GROUP BY status"
        )
        daily = query(
            tenant,
            """SELECT (created_at AT TIME ZONE 'UTC')::date AS day,
            count(*) AS total,count(*) FILTER(WHERE status='reviewed') AS reviewed
            FROM incidents WHERE tenant=:t AND created_at >= (((now() AT TIME ZONE 'UTC')::date - 29)::timestamp AT TIME ZONE 'UTC')
            GROUP BY 1 ORDER BY 1""",
        )
        counts = query(
            tenant,
            """SELECT
            (SELECT count(*) FROM evidence WHERE tenant=:t) AS evidence,
            (SELECT count(*) FROM agent_runs WHERE tenant=:t) AS attempts,
            (SELECT count(*) FROM agent_runs WHERE tenant=:t AND status='succeeded') AS succeeded,
            (SELECT count(*) FROM investigations WHERE tenant=:t) AS runs,
            (SELECT count(*) FROM patches WHERE tenant=:t AND verification IS NOT NULL) AS verified""",
        )[0]
        return dict(
            tenant=tenant,
            roles=roles,
            organization=query(tenant, "SELECT name,workspace FROM organizations WHERE tenant=:t")[
                0
            ],
            totals={r["status"]: r["n"] for r in totals},
            daily=daily,
            counts=counts,
        )

    @app.get("/dashboard/cases")
    def cases(
        tenant: Annotated[str, Depends(identity)],
        q: str = Query("", max_length=160),
        status: str = Query("", pattern="^(new|running|reviewed|failed|resolved)?$"),
        investigations: bool = False,
        offset: int = Query(0, ge=0),
    ):
        return query(
            tenant,
            """SELECT id,ticket,scenario,status,created_at,
            result->'review'->>'verdict' AS verdict,result->'review'->>'reason' AS reason,
            result->'hypothesis'->>'verdict' AS initial,result->'baseline'->>'verdict' AS baseline,
            result->'elapsed_ms' AS elapsed_ms,jsonb_array_length(result->'evidence') AS evidence_count
            FROM incidents WHERE tenant=:t AND (:s='' OR status=:s)
            AND (NOT :runs OR status IN ('running','reviewed','failed'))
            AND strpos(lower(id || ' ' || ticket || ' ' || scenario),lower(:q))>0
            ORDER BY created_at DESC,id LIMIT 51 OFFSET :o""",
            s=status,
            runs=investigations,
            q=q,
            o=offset,
        )

    @app.get("/dashboard/agents")
    def agents(
        tenant: Annotated[str, Depends(identity)],
        case: UUID | None = None,
        offset: int = Query(0, ge=0),
    ):
        return query(
            tenant,
            """SELECT case_id,run_id,agent,status,started_at,finished_at,
            round(extract(epoch FROM finished_at-started_at)*1000) AS duration
            FROM agent_runs WHERE tenant=:t AND (:case='' OR case_id=:case)
            ORDER BY started_at DESC,id LIMIT 51 OFFSET :o""",
            case=case.hex if case else "",
            o=offset,
        )

    @app.get("/dashboard/evidence")
    def signals(
        tenant: Annotated[str, Depends(identity)],
        q: str = Query("", max_length=160),
        offset: int = Query(0, ge=0),
    ):
        return query(
            tenant,
            """SELECT case_id,payload,collected_at FROM evidence
            WHERE tenant=:t AND strpos(lower(case_id || ' ' || CAST(payload AS text)),lower(:q))>0
            ORDER BY collected_at DESC,id LIMIT 51 OFFSET :o""",
            q=q,
            o=offset,
        )

    @app.get("/dashboard/evaluation")
    def evaluation(tenant: Annotated[str, Depends(identity)]):
        # Each rate has a denominator. Persisted patches exclude unsuccessful generation attempts.
        return query(
            tenant,
            """
        WITH retries AS (
            SELECT DISTINCT case_id,run_id FROM agent_runs
            WHERE tenant=:t AND status IN ('failed','cancelled')
        ), runs AS (
            SELECT count(*) FILTER(WHERE r.run_id IS NOT NULL) AS interrupted,
                count(*) FILTER(WHERE r.run_id IS NOT NULL AND i.status='reviewed') AS recovered,
                round(avg(extract(epoch FROM i.finished_at-i.started_at)*1000)) AS mean_ms
            FROM investigations i LEFT JOIN retries r USING(case_id,run_id)
            WHERE i.tenant=:t AND i.finished_at IS NOT NULL
        ), reviews AS (
            SELECT count(*) AS decisions,count(*) FILTER(WHERE decision='approved') AS accepted
            FROM approvals WHERE tenant=:t AND binding IS NOT NULL
        ), checks AS (
            SELECT count(*) AS candidates,
                count(*) FILTER(WHERE verification#>>'{before,regression}'='failed') AS reproduced,
                count(*) FILTER(WHERE verification#>>'{after,regression}'='passed'
                    AND verification#>'{after,observed}'=verification#>'{test,expected}') AS passed
            FROM patches WHERE tenant=:t AND verification IS NOT NULL
        ), policy AS (
            SELECT count(*) FILTER(WHERE outcome='deny') AS denied,
                count(*) FILTER(WHERE outcome='unavailable') AS unavailable
            FROM access_log WHERE tenant=:t
        )
        SELECT * FROM runs CROSS JOIN reviews CROSS JOIN checks CROSS JOIN policy
        """,
        )[0]

    @app.get("/dashboard/audit")
    def audit_log(tenant: Annotated[str, Depends(identity)], offset: int = Query(0, ge=0)):
        return query(
            tenant,
            """SELECT case_id,action,subject,outcome,at FROM access_log
            WHERE tenant=:t ORDER BY at DESC,id LIMIT 51 OFFSET :o""",
            o=offset,
        )
