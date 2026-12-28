import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from secrets import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles

from .checkout import Checkout, generate
from .models import Incident
from .workflow import investigate


class DashboardAssets(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304) and Path(path).parts[:1] == ("static",):
            response.headers["Cache-Control"] = "public, max-age=3600"
        return response


def build(store, agents, tokens, *, temporal=False, queue=None, security=None):
    from .notifications import dispatcher, register_notifications

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(dispatcher(store)) if security else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(
        lifespan=lifespan,
        title="ClientOps",
        version="0.1.0",
        description="Synthetic investigations, sandbox verification and reviewed draft proposals",
    )
    bearer = HTTPBearer(auto_error=False)
    assets = Path(__file__).parent / "static"
    app.mount("/console", StaticFiles(directory=assets), name="console")

    dashboard_files = assets.parents[1] / "frontend" / "out"
    dashboard_ready = bool(
        security
        and (dashboard_files / "_next").is_dir()
        and (dashboard_files / "index.html").is_file()
    )
    launch = assets.parent / "launch"

    @app.get("/launch", include_in_schema=False)
    def landing():
        return FileResponse(
            launch / "index.html",
            headers={
                "Content-Security-Policy": "default-src 'none'; media-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
            },
        )

    @app.get("/launch/{clip}.webm", include_in_schema=False)
    def walkthrough(clip: str):
        if clip not in {"setup", "review"}:
            raise HTTPException(404)
        return FileResponse(launch / (clip + ".webm"), media_type="video/webm")

    if dashboard_ready:
        app.mount(
            "/_next", DashboardAssets(directory=dashboard_files / "_next"), name="dashboard-assets"
        )

    @app.get("/", include_in_schema=False)
    def home():
        if not dashboard_ready:
            return console()
        return FileResponse(
            dashboard_files / "index.html",
            headers={
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                "Cache-Control": "no-store",
                "Referrer-Policy": "same-origin",
            },
        )

    @app.get("/classic", include_in_schema=False)
    def console():
        return FileResponse(
            assets / "index.html",
            headers={
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
                "Referrer-Policy": "same-origin",
            },
        )

    if security:
        from .access import PolicyUnavailable
        from .hardening import install, register_security
        from .identity import Identity
        from .onboarding import register_accounts
        from .workspaces import member, register_workspaces

        install(app)
        oidc = Identity()
        oidc.register(app)

    def identity(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ):
        if security:
            claims = oidc.authenticate(request, credentials)
            tenant = member(store, claims)
            if not tenant:
                raise HTTPException(403, "Invitation required")
            action = {
                "send_feedback": "read",
                "feedback_inbox": "manage_team",
                "acknowledge_feedback": "manage_team",
                "lab_results": "manage_team",
                "run_lab": "manage_team",
                "session": "read",
                "revoke_sessions": "read",
                "monitor": "read_audit",
                "notifications": "read",
                "read_notices": "read",
                "documents": "read",
                "document": "read",
                "ask_knowledge": "read",
                "save_document": "manage_catalog",
                "delete_document": "manage_catalog",
                "start_agents": "triage",
                "inbox": "read",
                "alert_detail": "read",
                "triage": "triage",
                "alert_channel": "manage_catalog",
                "support_ticket": "create",
                "catalog": "read",
                "index_repository": "manage_catalog",
                "fix_context": "review_patch",
                "generate_fix": "manage_catalog",
                "review_fix": "decide_patch",
                "test_repository": "manage_catalog",
                "search_repository": "triage",
                "telemetry_key": "manage_catalog",
                "telemetry_feed": "read",
                "save_application": "manage_catalog",
                "save_service": "manage_catalog",
                "remove_application": "manage_catalog",
                "remove_service": "manage_catalog",
                "check_application": "manage_catalog",
                "connections": "manage_integrations",
                "manage_connection": "manage_integrations",
                "invite": "invite",
                "rename_workspace": "manage_team",
                "roster": "manage_team",
                "change_role": "manage_team",
                "history": "read",
                "dashboard": "read",
                "cases": "read",
                "agents": "read",
                "signals": "read",
                "audit_log": "read_audit",
                "learning": "investigate",
                "give_feedback": "investigate",
                "learning_dataset": "read_audit",
                "compare_label": "manage_catalog",
                "analytics": "read_audit",
                "evaluation": "read_audit",
                "get": "read",
                "create": "create",
                "create_checkout": "create",
                "run": "investigate",
                "cancel": "cancel",
                "remediate": "remediate",
                "reviews": "review_patch",
                "inspect_patch": "review_patch",
                "decide": "decide_patch",
                "retry_draft": "publish_draft",
                "sync_pr": "publish_draft",
            }[request.scope["endpoint"].__name__]
            case = None
            run_id = None
            if "case_id" in request.path_params:
                try:
                    case = UUID(request.path_params["case_id"]).hex
                except ValueError:
                    raise HTTPException(404, "Incident not found") from None
                doc = store.get(tenant, case)
                if not doc:
                    raise HTTPException(404, "Incident not found")
                run_id = doc["run_id"]
            try:
                roles = security.check(
                    tenant,
                    claims["sub"],
                    claims.get("realm_access", {}).get("roles", []),
                    action,
                    case,
                    run_id=run_id,
                    invited=not claims.get("tenants"),
                )
            except PermissionError:
                raise HTTPException(403, "Insufficient permissions") from None
            except PolicyUnavailable:
                raise HTTPException(503, "Authorization unavailable") from None
            request.state.invited = not claims.get("tenants")
            request.state.principal = (claims["sub"], roles)
            return tenant
        if credentials:
            supplied = credentials.credentials.encode()
            for tenant, token in tokens.items():
                if compare_digest(token.encode(), supplied):
                    return tenant
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "mode": "synthetic",
            "orchestration": "temporal" if temporal else "inline",
            "authentication": "oidc" if security else "demo",
        }

    client = None

    async def temporal_request(tenant, case, cancel_run=None, grant=None):
        nonlocal client
        from temporalio.exceptions import WorkflowAlreadyStartedError
        from temporalio.service import RPCError

        from .temporal_client import QUEUE, connect, identifier, submit

        try:
            async with asyncio.timeout(10):
                if client is None:
                    client = await connect()
                if cancel_run:
                    await client.get_workflow_handle(
                        identifier(tenant, case), run_id=cancel_run
                    ).cancel()
                    return {"id": case, "status": "cancellation_requested"}
                handle = await submit(client, tenant, case, queue or QUEUE, grant=grant)
                return JSONResponse(
                    {"id": case, "status": "accepted", "run_id": handle.result_run_id},
                    status_code=202,
                    headers={"Location": f"/incidents/{case}"},
                )
        except WorkflowAlreadyStartedError:
            return store.get(tenant, case)
        except (RuntimeError, RPCError, TimeoutError, OSError):
            raise HTTPException(
                503, "Temporal unavailable. Check case status before retrying."
            ) from None

    if temporal:

        @app.post("/incidents/{case_id}/cancel", status_code=202)
        async def cancel(case_id: UUID, tenant: Annotated[str, Depends(identity)]):
            doc = store.get(tenant, case_id.hex)
            if not doc:
                raise HTTPException(404, "Incident not found")
            if doc["status"] != "running":
                raise HTTPException(409, "No running investigation")
            return await temporal_request(tenant, case_id.hex, doc["run_id"])

    if security:
        import subprocess

        from .alert_agents import register_agents
        from .alerts import register_alerts
        from .analytics import register_analytics
        from .applications import register_catalog
        from .approvals import register
        from .dashboard import register_dashboard
        from .fix_review import register_fixes
        from .integrations import github_settings, register_integrations
        from .knowledge import register_knowledge
        from .lab_api import register_lab
        from .learning import register_learning
        from .product import register_product
        from .remediation import SLOTS, Unsupported, engineer
        from .repositories import register_repositories
        from .telemetry import register_telemetry

        register_security(app, identity, store, oidc)
        register_learning(app, identity, store)
        register_notifications(app, identity, store)
        register_knowledge(app, identity, store)
        register_agents(app, identity, store, queue)
        register_alerts(app, identity, store)
        register_telemetry(app, identity, store)
        register_catalog(app, identity, store)
        register_repositories(app, identity, store)
        register_fixes(app, identity, store)
        register_integrations(app, identity, store)
        register(app, identity, store)
        register_dashboard(app, identity, store)
        register_product(app, identity, store)
        register_lab(app, identity)
        register_analytics(app, identity, store)
        register_accounts(app, store, identity, oidc)
        register_workspaces(app, store, identity, oidc)

        @app.post("/incidents/checkout", status_code=201)
        def create_checkout(data: Checkout, tenant: Annotated[str, Depends(identity)]):
            if not tenant.startswith("org_"):
                raise HTTPException(403, "Organization required")
            try:
                incident = generate(tenant, data)
            except RuntimeError:
                raise HTTPException(
                    503, "Local checkout unavailable. Check the commerce stack."
                ) from None
            return store.get(tenant, store.create(tenant, incident))

        @app.post("/incidents/{case_id}/remediation")
        def remediate(request: Request, case_id: UUID, tenant: Annotated[str, Depends(identity)]):
            case = case_id.hex
            doc = store.get(tenant, case)
            if not doc:
                raise HTTPException(404, "Incident not found")
            if doc["status"] != "reviewed" or not doc["run_id"]:
                raise HTTPException(409, "Review the incident before reproducing it.")
            cached = store.candidate(tenant, case, doc["run_id"])
            if cached:
                return cached
            if not SLOTS.acquire(blocking=False):
                raise HTTPException(429, "Sandbox busy. Retry later.")
            try:
                with store.connection(tenant) as db:
                    settings = github_settings(db, tenant)
                report = engineer(doc, tenant, settings)
                report["requested_by"] = request.state.principal[0]
                return store.candidate(tenant, case, doc["run_id"], report)
            except Unsupported as exc:
                raise HTTPException(409, str(exc)) from None
            except (RuntimeError, subprocess.SubprocessError, OSError, ValueError, KeyError):
                raise HTTPException(
                    503, "Sandbox verification unavailable. No patch applied."
                ) from None
            finally:
                SLOTS.release()

    @app.post("/incidents", status_code=201)
    def create(data: Incident, tenant: Annotated[str, Depends(identity)]):
        if tenant.startswith("org_") and data.scenario.startswith("live:"):
            raise HTTPException(403, "Use the workspace checkout to generate a live trace.")
        return store.get(tenant, store.create(tenant, data))

    @app.get("/incidents")
    def history(
        tenant: Annotated[str, Depends(identity)],
        limit: int = Query(25, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        return store.list_cases(tenant, limit, offset)

    @app.get("/incidents/{case_id}")
    def get(case_id: UUID, tenant: Annotated[str, Depends(identity)]):
        doc = store.get(tenant, case_id.hex)
        if doc is None:
            raise HTTPException(404, "Incident not found")
        return doc

    @app.post("/incidents/{case_id}/investigate")
    async def run(request: Request, case_id: UUID, tenant: Annotated[str, Depends(identity)]):
        case = case_id.hex
        doc = store.get(tenant, case)
        if not doc:
            raise HTTPException(404, "Incident not found")
        if doc["scenario"] == "alert":
            raise HTTPException(409, "Use alert triage for inbound incidents.")
        if doc["status"] == "reviewed":
            return doc
        if temporal:
            grant = security.delegate(tenant, case, *request.state.principal) if security else None
            return await temporal_request(tenant, case, grant=grant)
        if doc["status"] not in ("new", "failed") or not store.transition(
            tenant, case, doc["status"], "running", "started"
        ):
            raise HTTPException(409, "Investigation already started")
        try:
            scoped = agents
            if security:
                run_id = store.get(tenant, case)["run_id"]
                scoped = agents.scoped(security, tenant, case, run_id, request.state.principal)
            result = await investigate(scoped, store, tenant, case, doc["scenario"])
        except Exception:
            # No upstream messages, request bodies or bearer tokens are returned to callers.
            store.transition(tenant, case, "running", "failed", "dependency_failed")
            raise HTTPException(
                502, "Investigation could not collect or verify its evidence"
            ) from None
        if not store.transition(
            tenant, case, "running", "reviewed", "investigation_reviewed", result
        ):
            raise HTTPException(409, "Unexpected investigation state")
        return store.get(tenant, case)

    return app
