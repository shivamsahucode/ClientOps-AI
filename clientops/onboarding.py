"""Local, single-use team invitations for verified Keycloak users."""

import hashlib
import os
import secrets
import smtplib
import ssl
from email.message import EmailMessage
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .dbconfig import credential, setting
from .identity import ORIGIN
from .workspaces import applicant, enroll


class Invite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=254, pattern=r"^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


class Join(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^(north|south|org_[0-9a-f]{32})\.[A-Za-z0-9_-]{43}$")


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def register_accounts(app, store, identity, oidc):
    @app.post("/team/invitations", status_code=201)
    def invite(data: Invite, request: Request, tenant: Annotated[str, Depends(identity)]):
        code = tenant + "." + secrets.token_urlsafe(32)
        msg = EmailMessage()
        msg["From"] = os.getenv("CLIENTOPS_SMTP_FROM", "accounts@clientops.invalid")
        msg["To"] = data.email
        msg["Subject"] = f"Join the {tenant} team on ClientOps"
        msg.set_content(
            f"Register or sign in at {ORIGIN}/ with this email. Verify your email, then enter this single-use code for {tenant} support access within 24 hours.\n\n{code}\n"
        )
        with store.connection(tenant) as db:
            db.execute(
                text("""INSERT INTO team_invites(tenant,digest,email_digest,inviter)
                VALUES(:t,:d,:e,:s)"""),
                dict(
                    t=tenant,
                    d=digest(code),
                    e=digest(data.email.lower()),
                    s=request.state.principal[0],
                ),
            )
            try:
                host = os.getenv("CLIENTOPS_SMTP_HOST")
                if ORIGIN.startswith("https:") and not host:
                    raise HTTPException(503, "Configure company SMTP before sending invitations.")
                with smtplib.SMTP(
                    host or "127.0.0.1",
                    int(
                        setting("CLIENTOPS_SMTP_PORT", "587")
                        if host
                        else setting("MAILPIT_SMTP_PORT", "11025")
                    ),
                    timeout=5,
                ) as smtp:
                    if host:
                        smtp.starttls(context=ssl.create_default_context())
                        if os.getenv("CLIENTOPS_SMTP_USER"):
                            smtp.login(
                                os.environ["CLIENTOPS_SMTP_USER"],
                                credential("CLIENTOPS_SMTP_PASSWORD"),
                            )
                    smtp.send_message(msg)
            except OSError:
                raise HTTPException(503, "Local mailbox unavailable") from None
        return {"sent": True}

    @app.post("/team/join")
    def join(data: Join, request: Request):
        claims = applicant(store, oidc, request)
        tenant = data.code.split(".")[0]
        try:
            with store.connection(tenant) as db:
                result = db.scalar(
                    text("""UPDATE team_invites SET subject=:s,accepted_at=now()
                    WHERE tenant=:t AND digest=:d AND email_digest=:e AND expires_at>now()
                    AND subject IS NULL RETURNING tenant"""),
                    dict(
                        t=tenant,
                        s=claims["sub"],
                        e=digest(claims["email"].lower()),
                        d=digest(data.code),
                    ),
                )
                if result:
                    enroll(db, tenant, claims)
                if not result:
                    raise HTTPException(403, "Invalid or expired code for this email.")
        except IntegrityError:
            raise HTTPException(409, "Already joined.") from None
        return {"tenant": tenant}
