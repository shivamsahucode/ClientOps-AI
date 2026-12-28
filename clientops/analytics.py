"""Management aggregates. One statement gives all exports the same database snapshot."""

from typing import Annotated

from fastapi import Depends, Query
from sqlalchemy import text

REPORT = text("""
WITH bounds AS (
 SELECT (date_trunc('day',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')
        - (:days - 1)*interval '1 day' AS since, now() AS until
), verified AS (
 SELECT tenant,case_id,min(CAST(lifecycle#>>'{verification,at}' AS timestamptz)) AS verified_at
 FROM draft_receipts WHERE tenant=:t AND lifecycle->>'invalidated'='false'
 AND lifecycle#>>'{verification,at}' IS NOT NULL GROUP BY tenant,case_id
), cases AS (
 SELECT i.tenant,i.id AS case_id,i.created_at,i.status,
   coalesce(a.resolved_at,v.verified_at) AS closed,
   a.application_id,a.environment,a.source,a.service,a.team,a.fingerprint,a.occurrences,
   a.acknowledged_at,a.due_at,a.ai_job->>'status' AS agent_status
 FROM incidents i CROSS JOIN bounds b
 LEFT JOIN alerts a ON (a.tenant,a.case_id)=(i.tenant,i.id)
 LEFT JOIN verified v ON (v.tenant,v.case_id)=(i.tenant,i.id)
 WHERE i.tenant=:t AND i.created_at BETWEEN b.since AND b.until
), runs AS (
 SELECT r.case_id,extract(epoch FROM r.finished_at-r.started_at) AS seconds
 FROM investigations r JOIN cases USING(tenant,case_id)
 WHERE r.status='reviewed' AND r.finished_at>=r.started_at
), labels AS (
 SELECT DISTINCT ON (f.case_id) f.case_id,f.expected,f.snapshot->>'prediction' AS predicted
 FROM incident_feedback f JOIN cases USING(tenant,case_id)
 ORDER BY f.case_id,f.at DESC,f.id DESC
), candidates AS (
 SELECT coalesce(p.verification#>>'{after,regression}'='passed'
   AND p.verification#>'{after,observed}'=p.verification#>'{test,expected}',false) AS passed
 FROM patches p JOIN cases USING(tenant,case_id) WHERE p.verification IS NOT NULL
 UNION ALL
 SELECT opt->>'verified'='true' FROM fix_reviews f JOIN cases USING(tenant,case_id)
 CROSS JOIN LATERAL jsonb_array_elements(f.report->'candidates') opt
), decisions AS (
 SELECT a.decision::text AS choice FROM approvals a JOIN cases USING(tenant,case_id)
 WHERE a.binding IS NOT NULL
 UNION ALL SELECT f.decision->>'decision' FROM fix_reviews f JOIN cases USING(tenant,case_id)
), by_day AS (
 SELECT (created_at AT TIME ZONE 'UTC')::date AS day,count(*) AS total,count(closed) AS resolved
 FROM cases GROUP BY 1
), days AS (
 SELECT (b.since AT TIME ZONE 'UTC')::date + n AS day
 FROM bounds b CROSS JOIN generate_series(0,:days-1) n
), recurring AS (
 SELECT p.name AS application,c.environment,c.service,c.source,left(c.fingerprint,10) AS signature,
 count(*) AS incidents,sum(c.occurrences) AS occurrences
 FROM cases c JOIN applications p ON (p.tenant,p.id)=(c.tenant,c.application_id)
 GROUP BY p.id,p.name,c.environment,c.service,c.source,c.fingerprint
 HAVING sum(c.occurrences)>1
), traces AS (
 SELECT s.id AS service_id,x.trace_id,bool_or(x.failed) AS failed
 FROM services s JOIN telemetry_samples x ON (x.tenant,x.service_id)=(s.tenant,s.id)
 CROSS JOIN bounds b WHERE x.tenant=:t AND x.signal='traces' AND x.trace_id IS NOT NULL
 AND x.received_at BETWEEN b.since AND b.until
 GROUP BY s.id,x.trace_id
), reliability AS (
 SELECT p.name AS application,s.environment,s.name AS service,
 count(t.trace_id) AS traces,count(*) FILTER(WHERE NOT t.failed) AS healthy
 FROM services s JOIN applications p ON (p.tenant,p.id)=(s.tenant,s.application_id)
 LEFT JOIN traces t ON t.service_id=s.id WHERE s.tenant=:t GROUP BY p.id,p.name,s.id,s.environment,s.name
), teams AS (
 SELECT team,count(*) AS total,count(closed) AS resolved,count(acknowledged_at) AS acknowledged,
 count(*) FILTER(WHERE coalesce(acknowledged_at,closed,now())>due_at) AS overdue,
 avg(extract(epoch FROM closed-created_at)) AS seconds
 FROM cases WHERE team IS NOT NULL GROUP BY team
)
SELECT jsonb_build_object(
 'since',b.since,'until',b.until,
 'volume',(SELECT jsonb_build_object('total',count(*),'resolved',count(closed),
 'reviewed',count(*) FILTER(WHERE status='reviewed'),
 'mttr',avg(extract(epoch FROM closed-created_at)),
 'abstained',count(*) FILTER(WHERE agent_status IN ('insufficient','evidence_only')),
 'ai',count(*) FILTER(WHERE agent_status IN ('review','insufficient','evidence_only')))
 FROM cases),
 'runs',(SELECT jsonb_build_object('count',count(*),'average',avg(seconds),'cases',count(DISTINCT case_id)) FROM runs),
 'accuracy',(SELECT jsonb_build_object('hits',count(*) FILTER(WHERE predicted=expected),'count',count(*)) FROM labels),
 'patches',(SELECT jsonb_build_object('hits',count(*) FILTER(WHERE passed),'count',count(*)) FROM candidates),
 'approval',(SELECT jsonb_build_object('hits',count(*) FILTER(WHERE choice='approved'),'count',count(*)) FROM decisions
 WHERE choice IN ('approved','rejected','revision_requested')),
 'daily',(SELECT jsonb_agg(jsonb_build_object('day',day,'total',coalesce(total,0),'resolved',coalesce(resolved,0)) ORDER BY day)
 FROM days LEFT JOIN by_day USING(day)),
 'teams',coalesce((SELECT jsonb_agg(t ORDER BY total DESC,team) FROM teams t),'[]'),
 'services',coalesce((SELECT jsonb_agg(s ORDER BY traces DESC,application,service,environment) FROM reliability s),'[]'),
 'recurring',coalesce((SELECT jsonb_agg(r ORDER BY occurrences DESC,application,signature) FROM recurring r),'[]')
) FROM bounds b
""")


def register_analytics(app, identity, store):
    @app.get("/dashboard/analytics")
    def analytics(tenant: Annotated[str, Depends(identity)], days: int = Query(30, ge=1, le=90)):
        with store.connection(tenant) as db:
            return db.scalar(REPORT, dict(t=tenant, days=days))
