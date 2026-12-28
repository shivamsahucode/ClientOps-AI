"""Tenant-scoped inventory. Serialize catalog edits on their parent application."""

from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request
from pydantic import Field, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .integrations import read, route
from .live import telemetry_get
from .models import Strict
from .workspaces import Name

Environment = Literal["development", "staging", "production"]
Repo = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}$")
]


class Application(Strict):
    name: Name
    id: UUID | None = None


class Service(Strict):
    id: UUID | None = None
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")
    environment: Environment
    repositories: list[Repo] = Field(default_factory=list, max_length=20)
    monitoring: list[Literal["prometheus", "loki", "tempo"]] = Field(
        default_factory=list, max_length=3
    )
    dependencies: list[UUID] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique(self):
        for values in ([s.lower() for s in self.repositories], self.monitoring, self.dependencies):
            if len(set(values)) != len(values):
                raise ValueError("Duplicate association")
        return self


def lock(db, args):
    if not db.scalar(
        text("SELECT id FROM applications WHERE tenant=:t AND id=:a FOR UPDATE"), args
    ):
        raise HTTPException(404, "Application not found.")


def record(db, request, tenant, action, ident):
    db.execute(
        text("""INSERT INTO access_log(tenant,subject,action,outcome)
        VALUES(:t,:u,:a,'allow')"""),
        dict(t=tenant, u=request.state.principal[0], a=f"catalog:{action}:{ident}"),
    )


def probe(tenant, app, environment, config):
    labels = {"tenant": tenant, "application": str(app), "environment": environment}
    selector = ",".join(f'{k}="{v}"' for k, v in labels.items())
    query = "min by (tenant,application,environment,service) (up{" + selector + "})"
    doc = (
        telemetry_get("prometheus", "api/v1/query", config, params={"query": query})
        .raise_for_status()
        .json()
    )
    if doc["status"] != "success":
        raise ValueError
    found = {}
    for series in doc["data"]["result"]:
        metric = series["metric"]
        if all(metric.get(k) == v for k, v in labels.items()) and "service" in metric:
            found[metric["service"]] = {"1": "up", "0": "down"}.get(series["value"][1], "unknown")
    return found


def register_catalog(app, identity, store):
    @app.get("/applications")
    def catalog(tenant: Annotated[str, Depends(identity)]):
        with store.connection(tenant) as db:
            apps = {
                r.id: dict(id=r.id, name=r.name, services=[])
                for r in db.execute(
                    text("SELECT id,name FROM applications WHERE tenant=:t ORDER BY lower(name)"),
                    dict(t=tenant),
                )
            }
            for r in db.execute(
                text("""SELECT id,application_id,name,environment,repositories,monitoring,dependencies,
                    CASE WHEN checked_at>now()-interval '5 minutes' THEN health ELSE 'unknown' END AS health,
                    checked_at FROM services WHERE tenant=:t ORDER BY lower(name)"""),
                dict(t=tenant),
            ).mappings():
                if r.application_id in apps:
                    apps[r.application_id]["services"].append(dict(r))
            return list(apps.values())

    @app.post("/applications")
    def save_application(
        request: Request, data: Application, tenant: Annotated[str, Depends(identity)]
    ):
        with store.connection(tenant) as db:
            try:
                ident = db.scalar(
                    text(
                        "UPDATE applications SET name=:n WHERE tenant=:t AND id=:a RETURNING id"
                        if data.id
                        else "INSERT INTO applications(tenant,name) VALUES(:t,:n) RETURNING id"
                    ),
                    dict(t=tenant, n=data.name, a=data.id),
                )
            except IntegrityError:
                raise HTTPException(409, "Application name already in use.") from None
            if not ident:
                raise HTTPException(404, "Application not found.")
            record(db, request, tenant, "rename" if data.id else "register", ident)
            return {"id": ident}

    @app.post("/applications/{app_id}/services")
    def save_service(
        request: Request, app_id: UUID, data: Service, tenant: Annotated[str, Depends(identity)]
    ):
        args = dict(t=tenant, a=app_id, **data.model_dump())
        with store.connection(tenant) as db:
            lock(db, args)
            ids = set(
                db.scalars(
                    text(
                        """SELECT id FROM services WHERE tenant=:t AND application_id=:a AND environment=:environment"""
                    ),
                    args,
                )
            )
            if data.id and data.id not in ids:
                raise HTTPException(404, "Service not found in this environment.")
            if data.id in data.dependencies or not set(data.dependencies) <= ids:
                raise HTTPException(
                    422, "Select other services in this application and environment."
                )
            try:
                ident = db.scalar(
                    text(
                        """UPDATE services SET name=:name,repositories=:repositories,
                    monitoring=:monitoring,dependencies=CAST(:dependencies AS uuid[]),health=NULL,checked_at=NULL
                    WHERE tenant=:t AND application_id=:a AND id=:id RETURNING id"""
                        if data.id
                        else """INSERT INTO services(tenant,application_id,name,environment,repositories,monitoring,dependencies)
                    VALUES(:t,:a,:name,:environment,:repositories,:monitoring,CAST(:dependencies AS uuid[])) RETURNING id"""
                    ),
                    args,
                )
            except IntegrityError:
                raise HTTPException(
                    409, "Service name already in use in this environment."
                ) from None
            if data.id:
                db.execute(
                    text("""DELETE FROM code_indexes WHERE tenant=:t AND service_id=:id
                    AND NOT (repository=ANY(CAST(:repositories AS text[])))"""),
                    args,
                )
            record(db, request, tenant, "edit_service" if data.id else "add_service", ident)
            return {"id": ident}

    @app.post("/applications/{app_id}/remove")
    def remove_application(
        request: Request, app_id: UUID, tenant: Annotated[str, Depends(identity)]
    ):
        args = dict(t=tenant, a=app_id)
        with store.connection(tenant) as db:
            lock(db, args)
            if db.scalar(
                text("SELECT 1 FROM services WHERE tenant=:t AND application_id=:a"), args
            ):
                raise HTTPException(409, "Remove all services first.")
            db.execute(text("DELETE FROM applications WHERE tenant=:t AND id=:a"), args)
            record(db, request, tenant, "remove_application", app_id)
            return {"removed": True}

    @app.post("/applications/{app_id}/services/{service_id}/remove")
    def remove_service(
        request: Request, app_id: UUID, service_id: UUID, tenant: Annotated[str, Depends(identity)]
    ):
        args = dict(t=tenant, a=app_id, s=service_id)
        with store.connection(tenant) as db:
            lock(db, args)
            if db.scalar(
                text(
                    "SELECT 1 FROM services WHERE tenant=:t AND application_id=:a AND :s=ANY(dependencies)"
                ),
                args,
            ):
                raise HTTPException(409, "Remove incoming dependencies first.")
            if not db.scalar(
                text(
                    "DELETE FROM services WHERE tenant=:t AND application_id=:a AND id=:s RETURNING id"
                ),
                args,
            ):
                raise HTTPException(404, "Service not found.")
            record(db, request, tenant, "remove_service", service_id)
            return {"removed": True}

    @app.post("/applications/{app_id}/health/{environment}")
    def check_application(
        request: Request,
        app_id: UUID,
        environment: Environment,
        tenant: Annotated[str, Depends(identity)],
    ):
        args = dict(t=tenant, a=app_id, e=environment)
        with store.connection(tenant) as db:
            lock(db, args)
            services = db.execute(
                text("""SELECT id,name FROM services WHERE tenant=:t AND application_id=:a
                AND environment=:e AND 'prometheus'=ANY(monitoring)"""),
                args,
            ).all()
            if not services:
                raise HTTPException(409, "Associate a service with Prometheus first.")
            fallback = "unknown"
            try:
                cfg = route(tenant, "prometheus", read(db, tenant, "prometheus")[1])
                if cfg.get("disabled"):
                    raise HTTPException(409, "Reconnect Prometheus in Integrations.")
                found = probe(tenant, app_id, environment, cfg)
            except (
                RuntimeError,
                httpx.HTTPError,
                ValueError,
                KeyError,
                IndexError,
                TypeError,
                AttributeError,
            ):
                found = {}
                fallback = "unavailable"
            db.execute(
                text("""UPDATE services SET health=:h,checked_at=clock_timestamp()
                WHERE tenant=:t AND id=:s"""),
                [dict(t=tenant, s=s.id, h=found.get(s.name, fallback)) for s in services],
            )
            record(db, request, tenant, "health_" + environment, app_id)
            return {"checked": len(services), "available": fallback != "unavailable"}
