"""Short-lived, single-request credentials for loopback A2A."""

import hashlib
import json
import re
import time
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def issue(key, role, tenant, case, run, body):
    now = int(time.time())
    return jwt.encode(
        dict(
            iss="clientops-worker",
            aud=role,
            tenant=tenant,
            case=case,
            run=run,
            digest=hashlib.sha256(body).hexdigest(),
            iat=now,
            exp=now + 30,
            jti=uuid4().hex,
        ),
        key,
        algorithm="EdDSA",
    )


class Verifier:
    def __init__(self, public, role):
        self.key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public))
        self.role = role
        self.seen = {}

    def verify(self, token, body):
        try:
            claims = jwt.decode(
                token,
                self.key,
                algorithms=["EdDSA"],
                issuer="clientops-worker",
                audience=self.role,
                options={"require": ["exp", "iat", "jti", "tenant", "case", "run", "digest"]},
            )
            if claims["digest"] != hashlib.sha256(body).hexdigest():
                return False
            if (
                not re.fullmatch(r"north|south|org_[0-9a-f]{32}", claims["tenant"])
                or not claims["case"]
                or not claims["run"]
            ):
                return False
            if self.role in ("diagnostics", "changes"):
                payload = json.loads(body)["params"]["message"]["parts"][0]["text"]
                if json.loads(payload)["tenant"] != claims["tenant"]:
                    return False
            now = time.time()
            self.seen = {k: v for k, v in self.seen.items() if v > now}
            if claims["jti"] in self.seen:
                return False
            self.seen[claims["jti"]] = claims["exp"]
            return True
        except (jwt.PyJWTError, KeyError, TypeError, ValueError, IndexError):
            return False
