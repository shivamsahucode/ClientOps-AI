import json
import sqlite3
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from uuid import uuid4

from .models import Incident

SQL = """
CREATE TABLE IF NOT EXISTS incidents(
 tenant TEXT NOT NULL, id TEXT NOT NULL, ticket TEXT NOT NULL, scenario TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('new','running','reviewed','failed')),
 result TEXT, PRIMARY KEY(tenant,id)
);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, tenant TEXT NOT NULL, case_id TEXT NOT NULL,
 stage TEXT NOT NULL, at TEXT NOT NULL, detail TEXT NOT NULL,
 FOREIGN KEY(tenant,case_id) REFERENCES incidents(tenant,id)
);
CREATE TRIGGER IF NOT EXISTS no_event_updates BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'append-only events'); END;
CREATE TRIGGER IF NOT EXISTS no_event_deletes BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'append-only events'); END;
"""


class Store:
    def agent_run(self, tenant, case, agent):
        return nullcontext()

    def __init__(self, path: str):
        self.path = path
        with self.connection() as db:
            db.executescript(SQL)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _event(db, tenant, case, stage, detail):
        db.execute(
            "INSERT INTO events(tenant,case_id,stage,at,detail) VALUES(?,?,?,?,?)",
            (tenant, case, stage, datetime.now(timezone.utc).isoformat(), json.dumps(detail)),
        )

    def create(self, tenant: str, incident: Incident) -> str:
        case = uuid4().hex
        with self.connection() as db:
            db.execute(
                "INSERT INTO incidents VALUES(?,?,?,?,?,NULL)",
                (tenant, case, incident.ticket, incident.scenario, "new"),
            )
            self._event(db, tenant, case, "created", {})
        return case

    def list_cases(self, tenant, limit, offset):
        with self.connection() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,ticket,scenario,status FROM incidents WHERE tenant=? ORDER BY rowid DESC LIMIT ? OFFSET ?",
                    (tenant, limit, offset),
                )
            ]

    def get(self, tenant: str, case: str):
        with self.connection() as db:
            row = db.execute(
                "SELECT id,ticket,scenario,status,result FROM incidents WHERE tenant=? AND id=?",
                (tenant, case),
            ).fetchone()
            if not row:
                return None
            doc = dict(row)
            doc["result"] = json.loads(doc["result"]) if doc["result"] else None
            doc["timeline"] = [
                dict(stage=r["stage"], at=r["at"], detail=json.loads(r["detail"]))
                for r in db.execute(
                    "SELECT stage,at,detail FROM events WHERE tenant=? AND case_id=? ORDER BY seq",
                    (tenant, case),
                )
            ]
            return doc

    def transition(self, tenant, case, before, state, stage, result=None):
        with self.connection() as db:
            found = db.execute(
                "UPDATE incidents SET status=?,result=? WHERE tenant=? AND id=? AND status=?",
                (state, json.dumps(result) if result is not None else None, tenant, case, before),
            )
            if found.rowcount != 1:
                return False
            self._event(db, tenant, case, stage, {})
            return True

    def record(self, tenant, case, stage, detail):
        with self.connection() as db:
            self._event(db, tenant, case, stage, detail)
