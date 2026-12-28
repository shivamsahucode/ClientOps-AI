"""Authorized repository refresh and read-only code search."""

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import text

from .applications import Repo, lock, record
from .code_index import search, snapshot
from .github import configuration
from .integrations import github_settings
from .models import Strict
from .remediation import SLOTS as TEST_SLOTS
from .repo_sandbox import StaleRevision, bundle, execute

SOURCES = Path(__file__).resolve().parents[1] / ".tools" / "repositories"
SLOTS = BoundedSemaphore(2)


class Lookup(Strict):
    repository: Repo
    query: str = Field(default="", max_length=120)
    offset: int = Field(default=0, ge=0, le=2000)


class Run(Strict):
    repository: Repo
    revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    runtime: Literal["python", "node", "java"]


def source(db, args):
    # Only the operator can select filesystem paths. Clients supply a catalog name.
    config = SOURCES / (args["t"] + ".json")
    repo = args["repo"]
    if config.is_file():
        local = json.loads(config.read_text(encoding="utf-8-sig")).get(repo)
        if local:
            path = Path(local)
            if not path.is_absolute() or path.anchor.startswith("\\\\") or not path.is_dir():
                raise HTTPException(409, "Approved local source is unavailable.")
            return str(path.resolve()), None
    settings = github_settings(db, args["t"])
    if settings is None:
        cfg = configuration(args["t"])
        settings = dict(repository=cfg.get("GH_CONTEXT"), token=cfg.get("GH_READ_TOKEN"))
    if settings and settings.get("repository") == repo and settings.get("token"):
        return "https://github.com/" + repo + ".git", settings["token"]
    raise HTTPException(403, "Configure the matching GitHub reader or an approved local source.")


def current(db, args):
    row = (
        db.execute(
            text("""SELECT i.revision,i.files,i.indexed_at,i.sandbox_results FROM services s
        LEFT JOIN code_indexes i ON i.tenant=s.tenant AND i.service_id=s.id AND i.repository=:repo
        WHERE s.tenant=:t AND s.application_id=:a AND s.id=:sid AND :repo=ANY(s.repositories)"""),
            args,
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "Repository is not registered for this service.")
    return row


def register_repositories(app, identity, store):
    base = "/applications/{app_id}/services/{service_id}/code"

    @app.post(base + "/search")
    def search_repository(
        app_id: UUID, service_id: UUID, data: Lookup, tenant: Annotated[str, Depends(identity)]
    ):
        args = dict(t=tenant, a=app_id, sid=service_id, repo=data.repository)
        with store.connection(tenant) as db:
            row = current(db, args)
        return dict(
            revision=row["revision"],
            indexed_at=row["indexed_at"],
            sandbox_results=row["sandbox_results"] or {},
            **search(row["files"] or {}, data.query, data.offset),
        )

    @app.post(base + "/refresh")
    def index_repository(
        request: Request,
        app_id: UUID,
        service_id: UUID,
        data: Lookup,
        tenant: Annotated[str, Depends(identity)],
    ):
        args = dict(t=tenant, a=app_id, sid=service_id, repo=data.repository)
        if not SLOTS.acquire(blocking=False):
            raise HTTPException(429, "Both index workers are busy.")
        try:
            with store.connection(tenant) as db:
                old = current(db, args)
                authorized = source(db, args)
            revision, files, stats = snapshot(*authorized, old["files"] or {})
            payload = json.dumps(files)
            if len(payload) > 24000000:
                raise ValueError
            with store.connection(tenant) as db:
                lock(db, args)
                if (
                    current(db, args)["indexed_at"] != old["indexed_at"]
                    or source(db, args) != authorized
                ):
                    raise HTTPException(409, "Repository changed during indexing. Retry.")
                db.execute(
                    text("""INSERT INTO code_indexes(tenant,service_id,repository,revision,files)
                    VALUES(:t,:sid,:repo,:revision,CAST(:files AS jsonb))
                    ON CONFLICT(tenant,service_id,repository) DO UPDATE SET revision=excluded.revision,
                    files=excluded.files,indexed_at=now(),
                    sandbox_results=CASE WHEN code_indexes.revision=excluded.revision
                        THEN code_indexes.sandbox_results ELSE '{}'::jsonb END"""),
                    dict(**args, revision=revision, files=payload),
                )
                record(db, request, tenant, "index_repository", service_id)
            return dict(revision=revision, **stats)
        except (OSError, subprocess.SubprocessError, ValueError):
            raise HTTPException(
                422,
                "Check Git access, committed files and repository size limits. Previous index preserved.",
            ) from None
        finally:
            SLOTS.release()

    @app.post(base + "/sandbox")
    def test_repository(
        request: Request,
        app_id: UUID,
        service_id: UUID,
        data: Run,
        tenant: Annotated[str, Depends(identity)],
    ):
        args = dict(t=tenant, a=app_id, sid=service_id, repo=data.repository, rev=data.revision)
        if not TEST_SLOTS.acquire(blocking=False):
            raise HTTPException(429, "Sandbox busy. Retry later.")
        try:
            with store.connection(tenant) as db:
                if current(db, args)["revision"] != data.revision:
                    raise StaleRevision
                authorized = source(db, args)
            files = bundle(authorized, data.revision, data.runtime)
            if not files:
                raise HTTPException(422, "No supported files for this runtime.")
            with store.connection(tenant) as db:
                if current(db, args)["revision"] != data.revision or source(db, args) != authorized:
                    raise StaleRevision
                record(db, request, tenant, "sandbox_start_" + data.runtime, service_id)
            report = execute(files, data.runtime)
            report.update(revision=data.revision, finished=datetime.now(timezone.utc).isoformat())
            with store.connection(tenant) as db:
                lock(db, args)
                if not db.execute(
                    text("""UPDATE code_indexes SET sandbox_results=sandbox_results || CAST(:result AS jsonb)
                WHERE tenant=:t AND service_id=:sid AND repository=:repo AND revision=:rev"""),
                    dict(**args, result=json.dumps({data.runtime: report})),
                ).rowcount:
                    raise StaleRevision
                record(db, request, tenant, "sandbox_" + report["status"], service_id)
            return report
        except StaleRevision:
            raise HTTPException(
                409, "Revision changed. Refresh the index and review the new commit."
            ) from None
        except (OSError, subprocess.SubprocessError, ValueError, RuntimeError):
            raise HTTPException(
                503,
                "Sandbox unavailable. Check the approved source, input limits, local image and Docker cleanup.",
            ) from None
        finally:
            TEST_SLOTS.release()
