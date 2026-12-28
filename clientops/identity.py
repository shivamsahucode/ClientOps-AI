"""Local Keycloak authorization code + PKCE. Access tokens stay server-side."""

import hashlib
import os
import re
import secrets
import time
from threading import RLock
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse

from .dbconfig import TENANTS, setting

CLIENT = "clientops-console"
ORIGIN = os.getenv("CLIENTOPS_PUBLIC_ORIGIN", "http://127.0.0.1:8000")
TLS = ORIGIN.startswith("https://")
if ORIGIN != "http://127.0.0.1:8000" and not re.fullmatch(
    r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?", ORIGIN
):
    raise RuntimeError("Set a valid HTTPS origin")
CALLBACK = ORIGIN + "/auth/callback"


class Identity:
    def __init__(self):
        internal = os.getenv(
            "CLIENTOPS_KEYCLOAK_URL", "http://127.0.0.1:" + setting("KEYCLOAK_PORT", "18080")
        )
        self.issuer = (ORIGIN if TLS else internal) + "/realms/clientops"
        self.internal = internal + "/realms/clientops/protocol/openid-connect/"
        self.base = self.issuer + "/protocol/openid-connect/"
        self.keys = jwt.PyJWKClient(self.internal + "certs", timeout=4, lifespan=120)
        self.lock = RLock()
        self.sessions = {}
        self.pending = {}

    def verify(self, token, audience="clientops-api", *, signup=False):
        try:
            if (
                not token
                or len(token) > 16384
                or jwt.get_unverified_header(token).get("alg") != "RS256"
            ):
                raise ValueError()
            key = self.keys.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],
                audience=audience,
                issuer=self.issuer,
                options={"require": ["exp", "iat", "sub", "azp"]},
            )
            if claims["azp"] != CLIENT:
                raise ValueError()
            if audience != CLIENT:
                if claims.get("typ") != "Bearer":
                    raise ValueError()
                if claims.get("tenants") not in [[t] for t in TENANTS] and not (
                    signup
                    and claims.get("tenants") in (None, [])
                    and claims.get("email_verified") is True
                    and claims.get("email")
                ):
                    raise ValueError()
            return claims
        except jwt.PyJWKClientConnectionError:
            raise HTTPException(503, "Identity service unavailable") from None
        except (jwt.PyJWTError, ValueError, TypeError, KeyError):
            raise HTTPException(
                401, "Invalid or expired identity", headers={"WWW-Authenticate": "Bearer"}
            ) from None

    def authenticate(self, request, credentials):
        if "authorization" in request.headers:
            return self.verify(credentials.credentials if credentials else None)
        if request.method != "GET" and request.headers.get("origin") != ORIGIN:
            raise HTTPException(403, "Invalid request origin")
        sid = request.cookies.get("clientops")
        with self.lock:
            entry = self.sessions.get(sid)
            if not entry or entry[-1] <= time.time():
                self.sessions.pop(sid, None)
                raise HTTPException(401, "Session expired")
        claims = self.verify(entry[0], signup=True)
        with self.lock:
            if sid not in self.sessions:
                raise HTTPException(401, "Session revoked")
            self.sessions[sid] = (entry[0], claims["sub"], min(claims["exp"], time.time() + 900))
        return claims

    def count(self, subject):
        with self.lock:
            return sum(
                user == subject and until > time.time()
                for _, user, until in list(self.sessions.values())
            )

    def revoke(self, subject, keep):
        with self.lock:
            keys = [
                sid
                for sid, (_, user, _) in list(self.sessions.items())
                if user == subject and sid != keep
            ]
            for sid in keys:
                self.sessions.pop(sid, None)
            return len(keys)

    def register(self, app):
        @app.get("/auth/forgot")
        def forgot():
            return RedirectResponse(
                self.issuer + "/login-actions/reset-credentials?client_id=" + CLIENT
            )

        @app.get("/auth/login")
        def login(signup: bool = False, enroll_otp: bool = False):
            now = time.time()
            for cache in (self.sessions, self.pending):
                for k, v in list(cache.items()):
                    if v[-1] <= now:
                        cache.pop(k, None)
                if len(cache) >= 512:
                    raise HTTPException(429, "Too many sessions")
            state, nonce, verifier = [secrets.token_urlsafe(48) for _ in range(3)]
            self.pending[state] = (nonce, verifier, now + 300)
            challenge = jwt.utils.base64url_encode(
                hashlib.sha256(verifier.encode()).digest()
            ).decode()
            query = urlencode(
                dict(
                    **({"kc_action": "CONFIGURE_TOTP", "prompt": "login"} if enroll_otp else {}),
                    client_id=CLIENT,
                    response_type="code",
                    scope="openid email",
                    redirect_uri=CALLBACK,
                    state=state,
                    nonce=nonce,
                    code_challenge=challenge,
                    code_challenge_method="S256",
                )
            )
            reply = RedirectResponse(self.base + ("registrations?" if signup else "auth?") + query)
            reply.set_cookie(
                "clientops_state",
                state,
                max_age=300,
                secure=TLS,
                httponly=True,
                samesite="lax",
                path="/auth",
            )
            return reply

        @app.get("/auth/callback")
        def callback(request: Request, code: str, state: str, iss: str):
            if iss != self.issuer or request.cookies.get("clientops_state") != state:
                raise HTTPException(401, "Invalid sign-in state")
            entry = self.pending.pop(state, None)
            if not entry or entry[-1] <= time.time():
                raise HTTPException(401, "Expired sign-in")
            nonce, verifier, _ = entry
            try:
                response = httpx.post(
                    self.internal + "token",
                    trust_env=False,
                    timeout=6,
                    data={
                        "client_id": CLIENT,
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": CALLBACK,
                        "code_verifier": verifier,
                    },
                )
                response.raise_for_status()
                tokens = response.json()
                identity = self.verify(tokens["id_token"], CLIENT)
                access = self.verify(tokens["access_token"], signup=True)
                if identity.get("nonce") != nonce or identity["sub"] != access["sub"]:
                    raise ValueError()
            except (httpx.HTTPError, ValueError, KeyError):
                raise HTTPException(401, "Sign-in failed") from None
            sid = secrets.token_urlsafe(40)
            self.sessions.pop(request.cookies.get("clientops"), None)
            self.sessions[sid] = (
                tokens["access_token"],
                access["sub"],
                min(access["exp"], time.time() + 900),
            )
            reply = RedirectResponse(
                "/",
                status_code=303,
                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
            )
            reply.delete_cookie("clientops_state", path="/auth")
            reply.set_cookie(
                "clientops",
                sid,
                secure=TLS,
                httponly=True,
                samesite="strict",
                max_age=max(0, int(access["exp"] - time.time())),
            )
            return reply

        @app.post("/auth/logout")
        def logout(request: Request):
            if request.headers.get("origin") != ORIGIN:
                raise HTTPException(403, "Invalid request origin")
            self.sessions.pop(request.cookies.get("clientops"), None)
            reply = RedirectResponse("/", status_code=303)
            reply.delete_cookie("clientops")
            return reply
