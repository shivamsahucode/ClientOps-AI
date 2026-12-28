"""Authorization at the API and Temporal activity boundaries."""

import httpx
from sqlalchemy import text

from .dbconfig import setting

TOOLS = {"diagnostics": "obs", "changes": "deploy", "critic": "review", "communication": "draft"}


class PolicyUnavailable(RuntimeError):
    pass


class Access:
    def __init__(self, store):
        self.store = store
        self.url = (
            "http://"
            + setting("CLIENTOPS_OPA_HOST", "127.0.0.1")
            + ":"
            + setting("OPA_PORT", "18181")
            + "/v1/data/clientops/allow"
        )

    def check(self, tenant, subject, roles, action, case=None, **attrs):
        with self.store.connection(tenant) as db:
            membership = db.scalars(
                text("""SELECT m.role FROM memberships m JOIN users u
              ON u.tenant=m.tenant AND m.user_id=u.id WHERE u.tenant=:t AND u.subject=:sub"""),
                dict(t=tenant, sub=subject),
            ).all()
            active = sorted(set(membership).intersection(roles))
            invited = attrs.pop("invited", False)
            if tenant.startswith("org_") or invited or action in ("execute", "investigate"):
                managed = db.scalar(
                    text("SELECT role FROM workspace_members WHERE tenant=:t AND subject=:s"),
                    dict(t=tenant, s=subject),
                )
                if managed or invited or tenant.startswith("org_"):
                    active = (
                        [managed]
                        if managed and managed != "disabled" and (invited or managed in roles)
                        else []
                    )
            owner = None
            if action == "cancel":
                owner = db.scalar(
                    text("""SELECT subject FROM delegations WHERE tenant=:t
                  AND case_id=:c AND run_id=CAST(:r AS uuid)"""),
                    dict(t=tenant, c=case, r=attrs.get("run_id")),
                )
        data = dict(
            tenant=tenant,
            subject=subject,
            roles=active,
            action=action,
            resource_tenant=tenant,
            kind="agent" if action == "execute" else "user",
            owner=owner,
            **attrs,
        )
        try:
            response = httpx.post(self.url, json={"input": data}, trust_env=False, timeout=3)
            response.raise_for_status()
            answer = response.json()
            if not isinstance(answer, dict) or type(answer.get("result")) is not bool:
                raise ValueError()
            outcome = "allow" if answer["result"] else "deny"
        except (httpx.HTTPError, ValueError):
            outcome = "unavailable"
        with self.store.connection(tenant) as db:
            db.execute(
                text("""INSERT INTO access_log(tenant,subject,action,case_id,outcome)
              VALUES(:t,:sub,:a,:c,:o)"""),
                dict(
                    t=tenant,
                    sub=subject,
                    a=action if action != "execute" else "execute:" + attrs["agent"],
                    c=case,
                    o=outcome,
                ),
            )
        if outcome == "unavailable":
            raise PolicyUnavailable("Authorization service unavailable")
        if outcome != "allow":
            raise PermissionError("Authorization denied")
        return active

    def delegate(self, tenant, case, subject, roles):
        with self.store.connection(tenant) as db:
            return str(
                db.scalar(
                    text("""INSERT INTO delegations(tenant,case_id,subject,roles)
                VALUES(:t,:c,:s,:roles) RETURNING id"""),
                    dict(t=tenant, c=case, s=subject, roles=roles),
                )
            )

    def bind(self, tenant, case, run, grant):
        with self.store.connection(tenant) as db:
            row = db.execute(
                text("""UPDATE delegations SET run_id=CAST(:r AS uuid)
                WHERE tenant=:t AND case_id=:c AND id=CAST(:g AS uuid)
                AND (run_id=CAST(:r AS uuid) OR run_id IS NULL) AND expires_at>now()
                RETURNING subject,roles"""),
                dict(t=tenant, c=case, r=run, g=grant),
            ).first()
        if not row:
            raise PermissionError("Invalid delegation")
        self.check(tenant, row.subject, row.roles, "investigate", case)

    def principal(self, tenant, case, run):
        with self.store.connection(tenant) as db:
            row = db.execute(
                text("""SELECT subject,roles FROM delegations WHERE tenant=:t
              AND case_id=:c AND run_id=CAST(:r AS uuid) AND expires_at>now()"""),
                dict(t=tenant, c=case, r=run),
            ).one_or_none()
        if not row:
            raise PermissionError("Delegation expired")
        return row

    def authorize_agent(self, tenant, case, run, role, data, principal):
        doc = self.store.get(tenant, case)
        if role not in TOOLS or not doc or doc["run_id"] != run:
            raise PermissionError("Invalid execution scope")
        if role in ("diagnostics", "changes") and data != {
            "tenant": tenant,
            "scenario": doc["scenario"],
        }:
            raise PermissionError("Invalid evidence scope")
        self.check(
            tenant,
            *principal,
            "execute",
            case,
            agent=role,
            tool=TOOLS[role],
            status=doc["status"],
            scenario=data.get("scenario", doc["scenario"]),
            resource_scenario=doc["scenario"],
        )
