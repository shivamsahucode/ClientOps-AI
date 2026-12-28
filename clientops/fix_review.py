"""Scoped, non-publishing review of locally generated candidates."""

import json
import subprocess
from datetime import datetime, timezone
from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import text

from .applications import Repo, lock, record
from .approvals import require_member
from .dynamic_fix import Unsupported, propose
from .models import Strict
from .quality import eligible
from .repo_sandbox import StaleRevision, bundle
from .repositories import TEST_SLOTS, current, source

MODEL_SLOT = BoundedSemaphore(1)


class Target(Strict):
    repository: Repo


class Fix(Target):
    revision: str = Field(pattern="^[a-f0-9]{40}$")
    incident: UUID


class Review(Fix):
    proposal: UUID
    digest: str = Field(pattern="^[a-f0-9]{64}$")
    decision: Literal["approved", "rejected", "escalated"]


OPEN = """SELECT a.case_id,i.ticket FROM alerts a
    JOIN incidents i ON i.tenant=a.tenant AND i.id=a.case_id
    JOIN services s ON s.tenant=a.tenant AND s.application_id=a.application_id
      AND s.environment=a.environment AND lower(a.service)=lower(s.name)
    WHERE a.tenant=:t AND a.application_id=:a AND s.id=:sid AND a.resolved_at IS NULL"""


def validate(db, args):
    row = current(db, args)
    if row["revision"] != args["rev"]:
        raise StaleRevision
    ticket = db.execute(text(OPEN + " AND a.case_id=:c"), args).first()
    if not ticket:
        raise HTTPException(409, "Select an open alert for this service.")
    return row["files"], ticket.ticket


def register_fixes(app, identity, store):
    prefix = "/applications/{app_id}/services/{service_id}/code/fixes"

    @app.post(prefix)
    def fix_context(
        app_id: UUID, service_id: UUID, data: Target, tenant: Annotated[str, Depends(identity)]
    ):
        args = dict(t=tenant, a=app_id, sid=service_id, repo=data.repository)
        with store.connection(tenant) as db:
            revision = current(db, args)["revision"]
            if not revision:
                return dict(revision=None, alerts=[], reviews=[])
            alerts = (
                db.execute(text(OPEN + " ORDER BY a.last_seen DESC LIMIT 50"), args)
                .mappings()
                .all()
            )
            reviews = (
                db.execute(
                    text("""SELECT f.id,f.report,f.decision,f.case_id,i.ticket,f.created_at
              FROM fix_reviews f JOIN incidents i ON i.tenant=f.tenant AND i.id=f.case_id
              WHERE f.tenant=:t AND f.service_id=:sid AND f.repository=:repo AND f.revision=:rev
              ORDER BY f.created_at DESC LIMIT 10"""),
                    dict(**args, rev=revision),
                )
                .mappings()
                .all()
            )
            return dict(
                revision=revision,
                alerts=[dict(r) for r in alerts],
                reviews=[dict(r) for r in reviews],
            )

    @app.post(prefix + "/generate")
    def generate_fix(
        request: Request,
        app_id: UUID,
        service_id: UUID,
        data: Fix,
        tenant: Annotated[str, Depends(identity)],
    ):
        args = dict(
            t=tenant,
            a=app_id,
            sid=service_id,
            repo=data.repository,
            rev=data.revision,
            c=data.incident.hex,
        )
        if not MODEL_SLOT.acquire(False):
            raise HTTPException(429, "Local coding model busy.")
        try:
            with store.connection(tenant) as db:
                index, ticket = validate(db, args)
                authorized = source(db, args)
            if not TEST_SLOTS.acquire(False):
                raise HTTPException(429, "Sandbox busy.")
            try:
                files = bundle(authorized, data.revision, "python")
                try:
                    report = propose(ticket, index, files)
                except Unsupported as exc:
                    report = dict(status="escalated", reason=str(exc), candidates=[])
                except (ValueError, KeyError, SyntaxError, RecursionError):
                    report = dict(
                        status="escalated",
                        reason="Unsupported input or invalid local proposal. Review manually.",
                        candidates=[],
                    )
            finally:
                TEST_SLOTS.release()
            subject = request.state.principal[0]
            with store.connection(tenant) as db:
                lock(db, args)
                require_member(db, tenant, subject, {"admin"})
                if validate(db, args)[1] != ticket or source(db, args) != authorized:
                    raise StaleRevision
                ident = db.scalar(
                    text("""INSERT INTO fix_reviews(tenant,service_id,repository,revision,case_id,requested_by,report)
                    VALUES(:t,:sid,:repo,:rev,:c,:user,CAST(:report AS jsonb)) RETURNING id"""),
                    dict(**args, user=subject, report=json.dumps(report)),
                )
                record(db, request, tenant, "fix_" + report["status"], ident)
                store._event(
                    db,
                    tenant,
                    args["c"],
                    "fix_" + report["status"],
                    dict(proposal=str(ident), revision=data.revision),
                )
                return dict(id=ident)
        except StaleRevision:
            raise HTTPException(409, "Source or index changed. Refresh and retry.") from None
        except (httpx.HTTPError, subprocess.SubprocessError, RuntimeError, OSError, ValueError):
            raise HTTPException(
                503, "Check local Ollama, Git and Docker. No patch was applied."
            ) from None
        finally:
            MODEL_SLOT.release()

    @app.post(prefix + "/review")
    def review_fix(
        request: Request,
        app_id: UUID,
        service_id: UUID,
        data: Review,
        tenant: Annotated[str, Depends(identity)],
    ):
        args = dict(
            t=tenant,
            a=app_id,
            sid=service_id,
            repo=data.repository,
            rev=data.revision,
            c=data.incident.hex,
            id=data.proposal,
        )
        subject, roles = request.state.principal
        required = {"reviewer", "approver"} if data.decision == "escalated" else {"approver"}
        if not required.intersection(roles):
            raise HTTPException(403, "An independent approver is required.")
        try:
            if data.decision == "approved":
                with store.connection(tenant) as db:
                    validate(db, args)
                    authorized = source(db, args)
                bundle(authorized, data.revision, "python")
            with store.connection(tenant) as db:
                lock(db, args)
                require_member(db, tenant, subject, required)
                validate(db, args)
                if data.decision == "approved" and source(db, args) != authorized:
                    raise StaleRevision
                row = db.execute(
                    text("""SELECT requested_by,report FROM fix_reviews WHERE tenant=:t AND service_id=:sid
                    AND repository=:repo AND id=:id AND case_id=:c AND revision=:rev AND decision IS NULL FOR UPDATE"""),
                    args,
                ).first()
                if (
                    not row
                    or row.report["status"] != "pending"
                    or not any(
                        item["digest"] == data.digest
                        and item["verified"]
                        and eligible(item.get("qa"), data.digest)
                        for item in row.report["candidates"]
                    )
                ):
                    raise HTTPException(409, "Verified candidate unavailable or already reviewed.")
                if row.requested_by == subject:
                    raise HTTPException(403, "The requester cannot review their own fix.")
                result = dict(
                    decision=data.decision,
                    digest=data.digest,
                    subject=subject,
                    at=datetime.now(timezone.utc).isoformat(),
                )
                db.execute(
                    text(
                        "UPDATE fix_reviews SET decision=CAST(:decision AS jsonb) WHERE tenant=:t AND id=:id"
                    ),
                    dict(**args, decision=json.dumps(result)),
                )
                record(db, request, tenant, "fix_" + data.decision, data.proposal)
                store._event(
                    db,
                    tenant,
                    args["c"],
                    "fix_" + data.decision,
                    dict(proposal=str(data.proposal), digest=data.digest),
                )
                return dict(decision=data.decision)
        except StaleRevision:
            raise HTTPException(409, "Source or index changed. Regenerate the proposal.") from None
        except (subprocess.SubprocessError, OSError, ValueError):
            raise HTTPException(503, "Could not verify the source revision.") from None
