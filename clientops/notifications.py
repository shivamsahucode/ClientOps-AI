"""Workspace event feed and optional company-managed delivery."""

import asyncio
import json
import logging
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from typing import Annotated

import httpx
from fastapi import Depends, Request
from pydantic import Field
from sqlalchemy import text

from .dbconfig import credential, setting
from .models import Strict

REVIEWS = {
    "candidate_verified": "Patch approval requested",
    "fix_pending": "Fix approval requested",
    "review_escalated": "Patch review escalated",
    "fix_escalated": "Fix review escalated",
    "patch_approved": "Patch approved",
    "patch_rejected": "Patch rejected",
    "patch_revision_requested": "Patch revision requested",
    "fix_approved": "Fix approved",
    "fix_rejected": "Fix rejected",
    "draft_created": "Draft PR created",
    "draft_pending": "Draft publication pending",
}
GENERAL = {
    "created": "Incident opened",
    "alert_received": "Alert received",
    "alert_assign": "Incident assigned",
    "alert_acknowledge": "Incident acknowledged",
    "alert_resolve": "Incident resolved",
    "source_resolved": "Source recovered",
    "started": "Investigation started",
    "investigation_reviewed": "Investigation reviewed",
    "failure": "Investigation failed",
    "dependency_failed": "Investigation blocked",
    "pr_synced": "Pull request updated",
    "resolution_verified": "Resolution verified",
    "ai_completed": "AI investigation completed",
    "ai_failed": "AI investigation failed",
}
LABELS = GENERAL | REVIEWS


class Read(Strict):
    ids: list[int] = Field(min_length=1, max_length=50)


def stages(roles):
    return list(LABELS if set(roles) & {"admin", "reviewer", "approver", "auditor"} else GENERAL)


def draft(status):
    if status == "resolved":
        return "Our team has marked this issue resolved. Please let us know if you still experience the problem."
    if status == "reviewed":
        return "Our team has reviewed the issue. We will share an update when we have confirmed the next steps."
    return "We have received your report and are looking into the issue. We will update you as we learn more."


def register_notifications(app, identity, store):
    @app.get("/notifications")
    def notifications(request: Request, tenant: Annotated[str, Depends(identity)], before: int = 0):
        subject, roles = request.state.principal
        with store.connection(tenant) as db:
            params = dict(t=tenant, s=subject, stages=stages(roles), before=before)
            source = """ FROM events e LEFT JOIN notice_reads r ON r.tenant=e.tenant AND r.seq=e.seq AND r.subject=:s
                JOIN incidents i ON i.tenant=e.tenant AND i.id=e.case_id
                WHERE e.tenant=:t AND e.stage=ANY(:stages)"""
            unread = db.scalar(text("SELECT count(*)" + source + " AND r.seq IS NULL"), params)
            rows = db.execute(
                text(
                    """SELECT e.seq,e.case_id,e.stage,e.at,e.detail->>'team' AS team,
                e.detail->>'patch_id' AS patch,i.status,r.seq IS NULL AS unread,
                i.result->'report'->>'customer_draft' AS response"""
                    + source
                    + " AND (:before=0 OR e.seq<:before) ORDER BY e.seq DESC LIMIT 25"
                ),
                params,
            )
            items = []
            for row in rows:
                link = "#case/" + row.case_id
                if row.stage in REVIEWS and row.patch:
                    link = "#reviews/" + row.case_id + "/" + row.patch
                items.append(
                    dict(
                        id=row.seq,
                        case=row.case_id,
                        title=LABELS[row.stage],
                        at=row.at,
                        team=row.team,
                        unread=row.unread,
                        link=link,
                        draft=row.response
                        if row.response and row.status == "reviewed"
                        else draft(row.status),
                    )
                )
            return dict(items=items, unread=unread)

    @app.post("/notifications/read")
    def read_notices(request: Request, data: Read, tenant: Annotated[str, Depends(identity)]):
        subject, roles = request.state.principal
        with store.connection(tenant) as db:
            db.execute(
                text("""INSERT INTO notice_reads(tenant,subject,seq)
            SELECT tenant,:s,seq FROM events WHERE tenant=:t AND seq=ANY(:ids) AND stage=ANY(:stages)
            ON CONFLICT DO NOTHING"""),
                dict(t=tenant, s=subject, ids=data.ids, stages=stages(roles)),
            )
        return {"ok": True}


def send(channel, config, message, key):
    if channel == "webhook":
        url = credential(config["webhook_key"])
        if not url.startswith("https://"):
            raise ValueError
        httpx.post(
            url,
            json={"text": message},
            headers={"Idempotency-Key": key},
            trust_env=False,
            timeout=5,
        ).raise_for_status()
        return
    email = EmailMessage()
    email["Subject"] = "ClientOps · " + message.splitlines()[0]
    email["From"] = config.get("sender", "clientops@example.test")
    email["To"] = config["recipient"]
    email["Message-ID"] = f"<{key}@clientops.local>"
    email.set_content(message)
    if config.get("local"):
        with smtplib.SMTP(
            "127.0.0.1", int(setting("MAILPIT_SMTP_PORT", "11025")), timeout=5
        ) as smtp:
            smtp.send_message(email)
    else:
        with smtplib.SMTP(config["host"], int(config.get("port", 587)), timeout=5) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if config.get("username"):
                smtp.login(config["username"], credential(config["password_key"]))
            smtp.send_message(email)


def deliver(store, tenant, channel, config):
    args = dict(
        t=tenant,
        ch=channel,
        stages=list(set(config.get("stages", LABELS)) & LABELS.keys()),
        team=config.get("team", ""),
        since=config["since"],
    )
    with store.connection(tenant) as db:
        row = db.execute(
            text("""SELECT q.seq,e.case_id,e.stage,e.detail->>'team' AS team
        FROM notice_queue q JOIN events e USING(tenant,case_id,seq)
        WHERE q.tenant=:t AND q.channel=:ch AND q.attempts<5 AND q.due<=now() AND q.delivered IS NULL
        AND e.stage=ANY(:stages) AND e.at>=CAST(:since AS timestamptz)
        AND (:team='' OR e.detail->>'team'=:team)
        ORDER BY q.seq LIMIT 1 FOR UPDATE OF q SKIP LOCKED"""),
            args,
        ).first()
        if not row:
            return False
        key = f"{tenant}-{row.seq}-{channel}"
        msg = (
            LABELS[row.stage]
            + ("\nTeam: " + row.team if row.team else "")
            + "\nIncident: "
            + row.case_id
        )
        try:
            send(channel, config, msg, key)
            ok = True
        except Exception:
            logging.warning("Notification delivery failed for %s", key)
            ok = False
        db.execute(
            text("""UPDATE notice_queue SET attempts=attempts+1,
        due=now()+ interval '30 seconds' * power(2,attempts),
        delivered=CASE WHEN :ok THEN now() ELSE NULL END
        WHERE tenant=:t AND seq=:seq AND channel=:ch"""),
            dict(args, ok=ok, seq=row.seq),
        )
        return True


async def dispatcher(store):
    while True:
        try:
            routes = json.loads(os.environ.get("CLIENTOPS_NOTICE_ROUTES", "{}"))
            if not os.getenv("CLIENTOPS_PUBLIC_ORIGIN"):
                routes.setdefault(
                    "north",
                    {"local": True, "recipient": "operations@example.test", "since": "1970-01-01"},
                )
            for tenant, config in routes.items():
                if not re.fullmatch("north|south|org_[a-f0-9]{32}", tenant):
                    continue
                for channel, field in [("email", "recipient"), ("webhook", "webhook_key")]:
                    if not config.get(field):
                        continue
                    try:
                        for _ in range(10):
                            if not await asyncio.to_thread(deliver, store, tenant, channel, config):
                                break
                    except Exception:
                        logging.warning("Check notification delivery settings for %s", tenant)
        except Exception:
            logging.warning("Invalid notification configuration")
        await asyncio.sleep(5)
