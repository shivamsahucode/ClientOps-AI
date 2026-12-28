"""Verified users can own or join one workspace. Workspace IDs are server-generated."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request
from pydantic import StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .identity import ORIGIN
from .models import Strict

Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]


class Organization(Strict):
    name: Name
    workspace: Name


class Role(Strict):
    role: Literal["support", "investigator", "auditor", "admin", "reviewer", "approver", "disabled"]


def member(store, claims):
    if claims.get("tenants"):
        return claims["tenants"][0]
    with store.workspace.begin() as db:
        db.execute(text("SELECT set_config('clientops.subject',:s,true)"), dict(s=claims["sub"]))
        return db.scalar(
            text("SELECT tenant FROM workspace_members WHERE subject=:s"), dict(s=claims["sub"])
        )


def applicant(store, oidc, request):
    if request.headers.get("origin") != ORIGIN or "authorization" in request.headers:
        raise HTTPException(403, "Sign in through the dashboard.")
    claims = oidc.authenticate(request, None)
    if claims.get("email_verified") is not True or not claims.get("email") or member(store, claims):
        raise HTTPException(403, "A verified account without a team is required.")
    return claims


def enroll(db, tenant, claims, owner=False):
    params = dict(
        t=tenant, s=claims["sub"], e=claims["email"], owner=owner, r="admin" if owner else "support"
    )
    db.execute(
        text("INSERT INTO users(tenant,subject) VALUES(:t,:s) ON CONFLICT DO NOTHING"), params
    )
    db.execute(
        text(
            """INSERT INTO workspace_members(tenant,subject,email,owner,role) VALUES(:t,:s,:e,:owner,:r)"""
        ),
        params,
    )


def register_workspaces(app, store, identity, oidc):
    @app.post("/organizations", status_code=201)
    def create_org(data: Organization, request: Request):
        claims = applicant(store, oidc, request)
        tenant = "org_" + uuid4().hex
        try:
            with store.connection(tenant) as db:
                db.execute(text("INSERT INTO tenants(tenant) VALUES(:t)"), dict(t=tenant))
                db.execute(
                    text(
                        "INSERT INTO organizations(tenant,name,workspace) VALUES(:t,:name,:workspace)"
                    ),
                    dict(t=tenant, **data.model_dump()),
                )
                enroll(db, tenant, claims, True)
        except IntegrityError:
            raise HTTPException(409, "Already enrolled.") from None
        return {"tenant": tenant}

    @app.post("/workspace")
    def rename_workspace(data: Organization, tenant: Annotated[str, Depends(identity)]):
        with store.connection(tenant) as db:
            db.execute(
                text("UPDATE organizations SET name=:name,workspace=:workspace WHERE tenant=:t"),
                dict(t=tenant, **data.model_dump()),
            )
        return data

    @app.get("/team/members")
    def roster(request: Request, tenant: Annotated[str, Depends(identity)]):
        with store.connection(tenant) as db:
            return [
                dict(r)
                for r in db.execute(
                    text("""SELECT id,email,role,owner,subject=:s AS self
                FROM workspace_members WHERE tenant=:t ORDER BY owner DESC,email,id"""),
                    dict(t=tenant, s=request.state.principal[0]),
                ).mappings()
            ]

    @app.post("/team/members/{member_id}")
    def change_role(
        member_id: UUID, data: Role, request: Request, tenant: Annotated[str, Depends(identity)]
    ):
        if data.role in ("admin", "reviewer", "approver") and not tenant.startswith("org_"):
            raise HTTPException(403, "Privileged demo roles are managed in Keycloak.")
        params = dict(t=tenant, s=request.state.principal[0], id=member_id, r=data.role)
        with store.connection(tenant) as db:
            old = db.scalar(
                text("""SELECT role FROM workspace_members WHERE tenant=:t AND id=:id
                AND NOT owner AND subject<>:s FOR UPDATE"""),
                params,
            )
            if not old:
                raise HTTPException(404, "Member unavailable or protected.")
            db.execute(
                text("UPDATE workspace_members SET role=:r WHERE tenant=:t AND id=:id"), params
            )
            db.execute(
                text(
                    "INSERT INTO access_log(tenant,subject,action,outcome) VALUES(:t,:s,:action,'allow')"
                ),
                dict(**params, action=f"role:{member_id}:{old}->{data.role}"),
            )
        return data
