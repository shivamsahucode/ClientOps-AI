"""Exercise the local demo receipt in a rollback-only transaction with fake GitHub events."""

import json
import sys
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_lifecycle import HEAD, Lifecycle

from clientops import approvals
from clientops.postgres import PostgresStore


def replay(case, patch_id):
    fixture = Lifecycle()
    fixture.setUp()
    fixture.pr["head"]["ref"] = "clientops/" + patch_id
    subject = str(uuid4())

    def identity(request: Request):
        request.state.principal = (subject, ["approver"])
        return "north"

    store = PostgresStore()
    with store.engines["north"].connect() as db:

        @contextmanager
        def scoped(tenant):
            assert tenant == "north"
            yield db

        store.connection = scoped
        row = approvals.fetch(db, "north", case, patch_id, True)
        assert (
            row.pr_number
            and row.lifecycle
            and row.lifecycle["state"] == "draft"
            and not row.lifecycle["invalidated"]
        )
        fixture.pr.update(number=row.pr_number)
        fixture.pr["head"]["sha"] = fixture.review["commit_id"] = row.head_sha
        fixture.data = {
            key.replace("/1", "/" + str(row.pr_number), 1): v for key, v in fixture.data.items()
        }
        app = FastAPI()
        approvals.register(app, identity, store)
        endpoint = f"/incidents/{case}/patches/{patch_id}"
        frames = []

        def fake_sync(tenant, receipt, settings, publisher):
            fixture.row = receipt
            return fixture.refresh()

        with TestClient(app) as client, patch.object(approvals.lifecycle, "sync", fake_sync):

            def step(expected=200, **payload):
                r = client.post(endpoint + "/lifecycle", json=payload)
                assert r.status_code == expected, r.status_code
                packet = client.get(endpoint).json()
                result = packet["lifecycle"]
                frames.append(result)
                return result

            assert step()["review"] == "changes_requested"
            fixture.pr.update(draft=False, state="closed")
            assert step()["state"] == "closed"
            fixture.pr.update(merged=True)
            fixture.review.update(state="APPROVED")
            fixture.check.update(conclusion="success")
            target = step()["target"]
            assert target
            assert (
                step(verified_target=target, evidence="demo-26")["verification"]["reference"]
                == "demo-26"
            )
            assert (
                db.scalar(
                    text("SELECT stage FROM events WHERE case_id=:case ORDER BY seq DESC LIMIT 1"),
                    {"case": case},
                )
                == "resolution_verified"
            )
            fixture.pr["head"]["sha"] = HEAD if row.head_sha != HEAD else "c" * 40
            invalid = step(409, verified_target=target, evidence="stale")
            assert invalid["invalidated"] and not invalid["verification"]
        db.rollback()
        assert approvals.fetch(db, "north", case, patch_id).lifecycle == row.lifecycle
        return frames


if __name__ == "__main__":
    print(json.dumps(replay(*sys.argv[1:])))
