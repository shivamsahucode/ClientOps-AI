"""Generate a local synthetic checkout with the authenticated workspace's identity."""

import hmac
import re
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import Field

from .dbconfig import credential, setting
from .models import Incident, Strict


class Checkout(Strict):
    ticket: str = Field(min_length=1, max_length=1500)
    fault: Literal["INC-001", "INC-002", "INC-003", "INC-004", "INC-005", "INC-006"]


def generate(tenant: str, data: Checkout) -> Incident:
    if not re.fullmatch(r"org_[0-9a-f]{32}", tenant):
        raise PermissionError("Workspace required")
    key = credential("COMMERCE_WORKSPACE_KEY").encode()
    signature = hmac.digest(key, tenant.encode(), "sha256").hex()
    order = str(uuid4())
    try:
        response = httpx.post(
            f"http://127.0.0.1:{int(setting('COMMERCE_PORT', '19000'))}/checkout",
            headers={"Authorization": f"Bearer {tenant}.{signature}"},
            json={"fault": data.fault, "id": order},
            timeout=20,
            trust_env=False,
        )
        # The lab returns HTTP errors for intentionally failed checkouts.
        doc = response.json()
        if (
            response.status_code not in (409, 500, 502, 503, 504)
            or doc["id"] != order
            or doc["status"] != "failed"
        ):
            raise ValueError
        return Incident(ticket=data.ticket, scenario="live:" + doc["trace_id"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise RuntimeError("Checkout unavailable") from None
