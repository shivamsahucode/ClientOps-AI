"""North administrator lab on the loopback developer installation only."""

import json
import threading
from datetime import datetime, timezone
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, Request
from pydantic import Field

from .blind_lab import CACHE, TARGETS
from .lab_repair import investigate
from .models import Strict


class Experiment(Strict):
    package: str = Field(min_length=1, max_length=50)


def register_lab(app, identity):
    from .identity import ORIGIN

    if ORIGIN != "http://127.0.0.1:8000":
        return
    lock = threading.Lock()
    active = {}

    def owner(request: Request, tenant: Annotated[str, Depends(identity)]):
        if tenant != "north" or request.client.host not in ("127.0.0.1", "::1"):
            raise HTTPException(403, "Local lab administrator required")

    Owner = Annotated[None, Depends(owner)]

    def run(name):
        path = CACHE / name / "report.json"
        stamp = datetime.now(timezone.utc).isoformat()

        def save(data):
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(dict(data, started=stamp)), encoding="utf-8")
            temp.replace(path)

        try:
            save(dict(package=name, status="starting"))
            investigate(name, save)
        except Exception as exc:
            reason = "Check the Docker sandbox and pinned inputs."
            if isinstance(exc, httpx.HTTPError):
                reason = "Check the local Ollama service and model."
            prior = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            save(dict(prior, status="inconclusive", reason=reason))
        finally:
            with lock:
                active.clear()

    @app.get("/repair-lab")
    def lab_results(authorized: Owner):
        if not CACHE.is_dir():
            raise HTTPException(404, "Lab not prepared")
        with lock:
            current = active.get("name")
        reports = []
        for name, (version, repo, revision, _, _) in TARGETS.items():
            path = CACHE / name / "report.json"
            item = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if name != current and item.get("status") in ("starting", "checking", "generating"):
                item["status"] = "interrupted"
            reports.append(dict(item, package=name, version=version, repo=repo, revision=revision))
        return {"reports": reports, "active": current}

    @app.post("/repair-lab", status_code=202)
    def run_lab(data: Experiment, authorized: Owner):
        name = data.package
        if name not in TARGETS or not (CACHE / name / "index.js").is_file():
            raise HTTPException(422, "Prepare the pinned package before running.")
        with lock:
            if active:
                raise HTTPException(409, "Another experiment is running.")
            active["name"] = name
            threading.Thread(target=run, args=(name,), daemon=True).start()
        return {"package": name}
