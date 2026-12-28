"""Tenant-scoped reviews. Persist decisions before contacting GitHub."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import Field
from sqlalchemy import text

from . import lifecycle, publisher
from .dbconfig import setting
from .github import github_key
from .integrations import github_settings
from .models import Strict
from .quality import checkout_report, eligible
from .remediation import (
    RECIPES,
    Unsupported,
    approved_source,
    digest,
    healthy,
    propose_patch,
    scope,
)


class Binding(Strict):
    patch_id: str = Field(pattern=r"^[a-f0-9-]{36}$")
    repository: str = Field(max_length=140)
    base_revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    action: Literal["draft_pr"]


class Decision(Strict):
    binding: Binding
    decision: Literal["approved", "rejected", "revision_requested", "escalated"]
    note: str = Field(default="", max_length=800)


def validate_candidate(doc, report, binding, tenant="north", settings=None):
    try:
        repo = settings["repository"] if settings else setting(github_key(tenant, "REPO"))
        revision, reason, ids = scope(doc, repo, tenant)
        recipe = RECIPES[reason]
        source = approved_source(revision)
        candidate, diff = propose_patch(source, recipe)
        test = {"fault": recipe.fault, "expected": ["ok", 1, recipe.attempts]}
        if tenant != "north":
            test["tenant"] = tenant
        before, after = report["before"], report["after"]
        if (
            binding["action"] == "draft_pr"
            and binding["base_revision"] == revision
            and all(report[k] == binding[k] for k in ("repository", "base_revision", "digest"))
            and binding["repository"] == repo
            and report["diff"] == diff
            and digest(diff) == binding["digest"]
            and eligible(report.get("qa"), binding["digest"])
            and report["qa"] == checkout_report(binding["digest"], source, candidate, before, after)
            and report["evidence_ids"] == ids
            and report["function"] == recipe.function
            and report["sensitive_change"] == (recipe.function == "payment")
            and report["test"] == test
            and before["observed"] == [reason, recipe.charges, recipe.attempts]
            and after["observed"] == report["test"]["expected"]
            and before["regression"] == "failed"
            and after["regression"] == "passed"
            and healthy(before)
            and healthy(after)
            and all(
                {"legacy", "current", "merchant_block", "missing_region"} <= set(stage["controls"])
                for stage in (before, after)
            )
            and (
                recipe.fault != "INC-006"
                or all(
                    {"reject_unknown", "invalid_fees"} <= set(stage["controls"])
                    for stage in (before, after)
                )
            )
        ):
            return candidate
    except (Unsupported, KeyError, TypeError, RuntimeError):
        pass
    raise HTTPException(
        409, "Verification changed or is incomplete. A new verified investigation is required."
    )


SELECT = """SELECT p.id::text AS patch_id,p.repository,p.base_revision,p.digest,p.verification,
   p.case_id,p.run_id::text AS run_id,p.created_at,a.decision,a.note,a.binding,a.user_id,
   a.decided_at,d.lifecycle,d.pr_number,d.head_sha,
   EXISTS(SELECT 1 FROM events e WHERE e.tenant=p.tenant AND e.case_id=p.case_id AND e.run_id=p.run_id
          AND e.stage='review_escalated') AS escalated
   FROM patches p JOIN investigations i USING(tenant,case_id,run_id)
   LEFT JOIN approvals a ON a.tenant=p.tenant AND a.case_id=p.case_id AND a.run_id=p.run_id
       AND a.patch_id=p.id AND a.binding IS NOT NULL
   LEFT JOIN draft_receipts d ON d.tenant=p.tenant AND d.case_id=p.case_id AND d.run_id=p.run_id AND d.patch_id=p.id
   WHERE p.tenant=:t AND p.verification IS NOT NULL AND i.status='reviewed' """


def summary(row):
    binding = {k: getattr(row, k) for k in ("patch_id", "repository", "base_revision", "digest")}
    binding["action"] = "draft_pr"
    state = row.decision or ("escalated" if row.escalated else "pending")
    return dict(
        binding=binding,
        case_id=row.case_id,
        run_id=row.run_id,
        created_at=row.created_at,
        status="draft_created" if row.pr_number else state,
        decision=row.decision,
        note=row.note,
        decided_at=row.decided_at,
        lifecycle=getattr(row, "lifecycle", None),
        head_sha=row.head_sha,
        url=f"https://github.com/{row.repository}/pull/{row.pr_number}" if row.pr_number else None,
    )


def fetch(db, tenant, case, patch, lock=False):
    params = dict(t=tenant, c=case, p=patch)
    if lock:
        # Serialize concurrent decisions and retries without granting UPDATE on patches.
        if not db.scalar(
            text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key,0))"), {"key": str(patch)}
        ):
            raise HTTPException(409, "Another request is processing this patch.")
    row = db.execute(text(SELECT + " AND p.case_id=:c AND p.id=:p"), params).one_or_none()
    if not row:
        raise HTTPException(404, "Verified patch not found.")
    return row


def require_member(db, tenant, subject, roles):
    if tenant.startswith("org_"):
        role = db.scalar(
            text("""SELECT role FROM workspace_members
            WHERE tenant=:t AND subject=:s FOR SHARE"""),
            dict(t=tenant, s=subject),
        )
        if role not in roles:
            raise HTTPException(403, "Review permissions changed.")


class Refresh(Strict):
    publisher: bool = False
    verified_target: str | None = Field(default=None, max_length=256)
    evidence: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,48}$")


def register(app, identity, store):
    prefix = "/incidents/{case_id}/patches/{patch_id}"

    def current(tenant, case):
        doc = store.get(tenant, case)
        if not doc or doc["status"] != "reviewed":
            raise HTTPException(409, "Investigation is not reviewed.")
        return doc

    @app.get("/reviews")
    def reviews(
        request: Request,
        tenant: Annotated[str, Depends(identity)],
        offset: int = 0,
        drafts: bool = False,
    ):
        with store.connection(tenant) as db:
            rows = db.execute(
                text(
                    SELECT
                    + (" AND d.pr_number IS NOT NULL" if drafts else "")
                    + " ORDER BY p.created_at DESC,p.id LIMIT 50 OFFSET :offset"
                ),
                dict(t=tenant, offset=max(0, offset)),
            )
            return {"items": [summary(r) for r in rows], "roles": request.state.principal[1]}

    @app.get(prefix)
    def inspect_patch(case_id: UUID, patch_id: UUID, tenant: Annotated[str, Depends(identity)]):
        doc = current(tenant, case_id.hex)
        with store.connection(tenant) as db:
            row = fetch(db, tenant, case_id.hex, patch_id)
            if row.run_id != doc["run_id"]:
                raise HTTPException(409, "Stale patch.")
            return dict(
                summary(row),
                ticket=doc["ticket"],
                review=doc["result"]["review"],
                evidence=doc["result"]["evidence"],
                verification=row.verification,
                audit=[e for e in doc["timeline"] if e["detail"].get("patch_id") == str(patch_id)],
            )

    def send(tenant, case, patch, subject, binding):
        doc = current(tenant, case)
        with store.connection(tenant) as db:
            row = fetch(db, tenant, case, patch, True)
            if (
                row.run_id != doc["run_id"]
                or row.decision != "approved"
                or row.binding != binding
                or summary(row)["binding"] != binding
            ):
                raise HTTPException(409, "A matching approval is required.")
            if row.pr_number:
                return summary(row)
            require_member(db, tenant, subject, {"approver"})
            settings = github_settings(db, tenant)
            content = validate_candidate(doc, row.verification, binding, tenant, settings)
            details = {"patch_id": str(patch), "subject": subject, "digest": row.digest}
            try:
                head, number = publisher.publish(binding, content, tenant, settings)
            except publisher.PublicationError as exc:
                store._event(
                    db, tenant, case, "draft_pending", dict(details, reason=str(exc)), row.run_id
                )
                return dict(summary(row), publication_error=str(exc))
            db.execute(
                text("""INSERT INTO draft_receipts(tenant,case_id,run_id,patch_id,user_id,head_sha,pr_number)
                VALUES(:t,:c,:r,:p,:u,:sha,:n)"""),
                dict(
                    t=tenant, c=case, r=UUID(row.run_id), p=patch, u=row.user_id, sha=head, n=number
                ),
            )
            store._event(
                db,
                tenant,
                case,
                "draft_created",
                dict(details, head_sha=head, number=number),
                row.run_id,
            )
            return summary(fetch(db, tenant, case, patch))

    @app.post(prefix + "/lifecycle")
    def sync_pr(
        request: Request,
        case_id: UUID,
        patch_id: UUID,
        data: Refresh,
        tenant: Annotated[str, Depends(identity)],
    ):
        subject = request.state.principal[0]
        case = case_id.hex
        doc = current(tenant, case)
        with store.connection(tenant) as db:
            require_member(db, tenant, subject, {"approver"})
            row = fetch(db, tenant, case, patch_id, True)
            if (
                not row.pr_number
                or row.run_id != doc["run_id"]
                or row.decision != "approved"
                or row.binding != summary(row)["binding"]
            ):
                raise HTTPException(409, "Current approved draft receipt required.")
            result = lifecycle.sync(tenant, row, github_settings(db, tenant), data.publisher)
            previous = row.lifecycle or {}
            if data.verified_target:
                if (
                    not data.evidence
                    or data.verified_target != result["target"]
                    or data.verified_target != previous.get("target")
                ):
                    # Save any newly discovered drift even on a stale verification.
                    stale = True
                else:
                    stale = False
                    result["verification"] = dict(
                        subject=subject, at=result["checked"], reference=data.evidence
                    )
            else:
                stale = False
            db.execute(
                text("""UPDATE draft_receipts SET lifecycle=:value
                WHERE tenant=:t AND case_id=:c AND run_id=:r AND patch_id=:p"""),
                dict(value=Jsonb(result), t=tenant, c=case, r=UUID(row.run_id), p=patch_id),
            )
            if any(previous.get(k) != v for k, v in result.items() if k != "checked"):
                details = {
                    k: result[k]
                    for k in (
                        "state",
                        "head",
                        "invalidated",
                        "review",
                        "ci",
                        "deployment",
                        "merge",
                        "verification",
                    )
                }
                store._event(
                    db,
                    tenant,
                    case,
                    "resolution_verified" if result["verification"] else "pr_synced",
                    dict(details, patch_id=str(patch_id), number=row.pr_number, subject=subject),
                    row.run_id,
                )
        if stale:
            raise HTTPException(
                409, "Deployment evidence changed or missing. Review the refreshed status."
            )
        return result

    @app.post(prefix + "/decision")
    def decide(
        request: Request,
        case_id: UUID,
        patch_id: UUID,
        data: Decision,
        tenant: Annotated[str, Depends(identity)],
    ):
        case = case_id.hex
        doc = current(tenant, case)
        subject, roles = request.state.principal
        choice = data.decision
        if choice != "escalated" and "approver" not in roles:
            raise HTTPException(403, "An approver is required.")
        if choice != "approved" and not data.note.strip():
            raise HTTPException(422, "Provide a review reason.")
        binding = data.binding.model_dump()
        with store.connection(tenant) as db:
            row = fetch(db, tenant, case, patch_id, True)
            if row.run_id != doc["run_id"] or binding != summary(row)["binding"] or row.decision:
                raise HTTPException(409, "Patch changed or decision already recorded.")
            details = dict(binding, subject=subject, note=data.note.strip())
            require_member(
                db,
                tenant,
                subject,
                {"reviewer", "approver"} if choice == "escalated" else {"approver"},
            )
            if choice == "escalated":
                if row.escalated:
                    raise HTTPException(409, "Already escalated.")
                store._event(db, tenant, case, "review_escalated", details, row.run_id)
                return summary(fetch(db, tenant, case, patch_id))
            if choice == "approved":
                validate_candidate(
                    doc, row.verification, binding, tenant, github_settings(db, tenant)
                )
                if row.verification.get("requested_by") == subject or db.scalar(
                    text("""SELECT 1 FROM delegations WHERE tenant=:t AND case_id=:c
                         AND run_id=:r AND subject=:s"""),
                    dict(t=tenant, c=case, r=UUID(row.run_id), s=subject),
                ):
                    raise HTTPException(403, "A different human must approve this investigation.")
            if tenant.startswith("org_"):
                # Keep the foreign key for historical decisions after a member changes roles.
                db.execute(
                    text("""INSERT INTO memberships(tenant,user_id,role)
                    SELECT tenant,id,'approver' FROM users WHERE tenant=:t AND subject=:s
                    ON CONFLICT DO NOTHING"""),
                    dict(t=tenant, s=subject),
                )
            db.execute(
                text("""INSERT INTO approvals(tenant,case_id,run_id,patch_id,user_id,action,decision,binding,note)
                SELECT tenant,:c,:r,:p,id,'draft_pr',:choice,:binding,:note FROM users WHERE tenant=:t AND subject=:s
                RETURNING user_id"""),
                dict(
                    t=tenant,
                    c=case,
                    r=UUID(row.run_id),
                    p=patch_id,
                    s=subject,
                    choice=choice,
                    binding=Jsonb(binding),
                    note=data.note.strip(),
                ),
            ).scalar_one()
            store._event(db, tenant, case, "patch_" + choice, details, row.run_id)
            if choice != "approved":
                return summary(fetch(db, tenant, case, patch_id))
        return send(tenant, case, patch_id, subject, binding)

    @app.post(prefix + "/draft")
    def retry_draft(
        request: Request,
        case_id: UUID,
        patch_id: UUID,
        data: Binding,
        tenant: Annotated[str, Depends(identity)],
    ):
        return send(tenant, case_id.hex, patch_id, request.state.principal[0], data.model_dump())
