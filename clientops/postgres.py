import asyncio
import json
import re
from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import text

from .dbconfig import TENANTS, engine


class PostgresStore:
    def __init__(self):
        self.workspace = engine("workspace")
        self.engines = {t: engine(t) for t in TENANTS}
        for tenant, db in self.engines.items():
            with db.connect() as conn:
                if conn.execute(text("SELECT tenant FROM tenants")).scalars().all() != [tenant]:
                    raise RuntimeError("Unexpected database tenant scope")

    def close(self):
        self.workspace.dispose()
        for db in self.engines.values():
            db.dispose()

    @contextmanager
    def connection(self, tenant):
        if tenant in TENANTS:
            with self.engines[tenant].begin() as db:
                yield db
            return
        if not re.fullmatch(r"org_[0-9a-f]{32}", tenant):
            raise KeyError(tenant)
        with self.workspace.begin() as db:
            db.execute(text("SELECT set_config('clientops.tenant',:t,true)"), dict(t=tenant))
            yield db

    @staticmethod
    def _event(db, tenant, case, stage, detail, run=None):
        db.execute(
            text("""INSERT INTO events(tenant,case_id,stage,detail,run_id)
                      VALUES(:t,:c,:s,CAST(:d AS jsonb),:r)"""),
            dict(t=tenant, c=case, s=stage, d=json.dumps(detail), r=run),
        )

    def create(self, tenant, incident):
        case = uuid4().hex
        with self.connection(tenant) as db:
            db.execute(
                text("""INSERT INTO incidents(tenant,id,ticket,scenario,status)
                     VALUES(:t,:c,:ticket,:scenario,'new')"""),
                dict(t=tenant, c=case, **incident.model_dump()),
            )
            self._event(db, tenant, case, "created", {})
        return case

    def list_cases(self, tenant, limit, offset):
        with self.connection(tenant) as db:
            return [
                dict(r)
                for r in db.execute(
                    text("""SELECT id,ticket,scenario,status FROM incidents
                WHERE tenant=:t ORDER BY created_at DESC,id LIMIT :n OFFSET :o"""),
                    dict(t=tenant, n=limit, o=offset),
                ).mappings()
            ]

    def get(self, tenant, case):
        params = dict(t=tenant, c=case)
        with self.connection(tenant) as db:
            row = (
                db.execute(
                    text("""SELECT id,ticket,scenario,status,result FROM incidents
                WHERE tenant=:t AND id=:c FOR SHARE"""),
                    params,
                )
                .mappings()
                .first()
            )
            if not row:
                return None
            timeline = db.execute(
                text("""SELECT stage,at,detail FROM events
                WHERE tenant=:t AND case_id=:c ORDER BY seq"""),
                params,
            ).mappings()
            run = db.scalar(
                text("""SELECT run_id::text FROM investigations
                WHERE tenant=:t AND case_id=:c ORDER BY started_at DESC LIMIT 1"""),
                params,
            )
            return dict(
                row, run_id=run, timeline=[dict(r, at=r["at"].isoformat()) for r in timeline]
            )

    def candidate(self, tenant, case, run, report=None):
        params = dict(t=tenant, c=case, r=run)
        with self.connection(tenant) as db:
            if report is not None:
                params.update(
                    repo=report["repository"],
                    sha=report["base_revision"],
                    digest=report["digest"],
                    data=json.dumps(report),
                )
                patch = db.scalar(
                    text("""INSERT INTO patches
                    (tenant,case_id,run_id,repository,base_revision,artifact_ref,digest,verification)
                    SELECT tenant,case_id,run_id,:repo,:sha,'sha256:' || :digest,:digest,CAST(:data AS jsonb)
                    FROM investigations WHERE tenant=:t AND case_id=:c AND run_id=CAST(:r AS uuid)
                    AND status='reviewed' ON CONFLICT DO NOTHING RETURNING id"""),
                    params,
                )
                if patch:
                    self._event(
                        db,
                        tenant,
                        case,
                        "candidate_verified",
                        {
                            "patch_id": str(patch),
                            "digest": report["digest"],
                            "status": report["status"],
                        },
                        run,
                    )
            row = db.execute(
                text("""SELECT id,verification FROM patches WHERE tenant=:t AND case_id=:c
                AND run_id=CAST(:r AS uuid) AND verification IS NOT NULL"""),
                params,
            ).first()
            if row:
                return dict(row.verification, patch_id=str(row.id))
            if report is not None:
                raise RuntimeError("Stale investigation")
            return None

    def transition(self, tenant, case, before, state, stage, result=None, *, run_id=None):
        p = dict(
            t=tenant, c=case, b=before, s=state, payload=json.dumps(result) if result else None
        )
        with self.connection(tenant) as db:
            if run_id:
                # Serialize re-deliveries, including a lost ACK after a committed write.
                db.execute(text("SELECT id FROM incidents WHERE tenant=:t AND id=:c FOR UPDATE"), p)
                p["run"] = run_id
                current = db.scalar(
                    text("""SELECT status FROM investigations
                    WHERE tenant=:t AND case_id=:c AND run_id=CAST(:run AS uuid)"""),
                    p,
                )
                if current == state:
                    return True
                if (state == "running" and current is not None) or (
                    state != "running" and current != "running"
                ):
                    return False
            changed = db.execute(
                text("""UPDATE incidents SET status=:s,result=CAST(:payload AS jsonb)
                WHERE tenant=:t AND id=:c AND status=:b RETURNING id"""),
                p,
            ).first()
            if not changed:
                return False
            if state == "running":
                p["run"] = run_id or str(uuid4())
                query = "INSERT INTO investigations(tenant,case_id,status,run_id) VALUES(:t,:c,:s,CAST(:run AS uuid)) RETURNING run_id"
            else:
                query = """UPDATE investigations SET status=:s,finished_at=now()
                       WHERE tenant=:t AND case_id=:c AND status='running' RETURNING run_id"""
            run = db.execute(text(query), p).scalar_one()
            if run_id and state != "running":
                db.execute(
                    text("""UPDATE agent_runs SET status='cancelled',finished_at=now()
                    WHERE tenant=:t AND case_id=:c AND run_id=CAST(:run AS uuid) AND status='running'"""),
                    p,
                )
            if result:
                for item in result["evidence"]:
                    db.execute(
                        text("""INSERT INTO evidence(tenant,case_id,run_id,source_id,source,payload)
                        VALUES(:t,:c,:r,:eid,:source,CAST(:data AS jsonb))"""),
                        dict(
                            t=tenant,
                            c=case,
                            r=run,
                            eid=item["id"],
                            source=item["source"],
                            data=json.dumps(item),
                        ),
                    )
                for kind in ("hypothesis", "review"):
                    db.execute(
                        text("""INSERT INTO hypotheses(tenant,case_id,run_id,kind,payload)
                        VALUES(:t,:c,:r,:k,CAST(:data AS jsonb))"""),
                        dict(t=tenant, c=case, r=run, k=kind, data=json.dumps(result[kind])),
                    )
            self._event(db, tenant, case, stage, {}, run)
        return True

    @contextmanager
    def agent_run(self, tenant, case, agent, *, run_id=None):
        # Do not hold a pooled connection open during a network call.
        with self.connection(tenant) as db:
            run, execution = db.execute(
                text("""
                INSERT INTO agent_runs(tenant,case_id,run_id,agent)
                SELECT tenant,case_id,run_id,:agent FROM investigations
                WHERE tenant=:t AND case_id=:c AND status='running'
                    AND run_id=coalesce(CAST(:expected AS uuid),run_id) FOR SHARE
                RETURNING run_id,id
            """),
                dict(t=tenant, c=case, agent=agent, expected=run_id),
            ).one()
        status = "failed"
        try:
            yield
            status = "succeeded"
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        finally:
            with self.connection(tenant) as db:
                db.execute(
                    text("""
                    UPDATE agent_runs SET status=:s, finished_at=clock_timestamp()
                    WHERE tenant=:t AND case_id=:c AND run_id=:r AND id=:id
                    AND status='running' RETURNING id
                """),
                    dict(t=tenant, c=case, r=run, id=execution, s=status),
                ).scalar_one_or_none()

    def record(self, tenant, case, stage, detail, *, run_id=None):
        with self.connection(tenant) as db:
            run = db.execute(
                text("""SELECT run_id FROM investigations WHERE tenant=:t
                AND case_id=:c AND status='running' FOR UPDATE"""),
                dict(t=tenant, c=case),
            ).scalar_one()
            if run_id:
                if str(run) != run_id:
                    raise ValueError("Stale investigation")
                if db.scalar(
                    text("""SELECT 1 FROM events WHERE tenant=:t AND case_id=:c
                    AND run_id=:r AND stage=:s"""),
                    dict(t=tenant, c=case, r=run, s=stage),
                ):
                    return
            self._event(db, tenant, case, stage, detail, run)
