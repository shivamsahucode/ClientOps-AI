"""One image, five independently running services. Synthetic orders only."""

import hmac
import os
import re
import secrets
import time
from typing import Literal
from uuid import UUID, uuid4

import httpx
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from opentelemetry import propagate, trace
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import BaseModel, ConfigDict, Field
from telemetry import REVISION, SERVICE, emit, ids, operation, tracer

app = FastAPI(title="Commerce / " + SERVICE)


class Cart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID = Field(default_factory=uuid4)
    sku: Literal["mug", "bag"] = "mug"
    quantity: int = Field(default=1, ge=1, le=10)
    version: Literal["v17", "v18"] = "v18"
    fault: Literal[
        "none",
        "INC-001",
        "INC-002",
        "INC-003",
        "INC-004",
        "INC-005",
        "INC-006",
        "INC-007",
        "INC-008",
        "INC-009",
    ] = "none"


class Order(Cart):
    tenant: str = Field(pattern=r"^(north|south|org_[0-9a-f]{32})$")
    amount: int = 0
    attempt: int = 1


class Failure(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason


@app.get("/health")
def health():
    with psycopg.connect(connect_timeout=2) as db:
        db.execute("SELECT 1")
    return {"service": SERVICE, "revision": REVISION}


def authenticate(authorization: str = Header(default="")):
    for tenant in ("north", "south"):
        if secrets.compare_digest(
            authorization.encode(), ("Bearer " + os.environ[tenant.upper() + "_KEY"]).encode()
        ):
            return tenant
    match = re.fullmatch(r"Bearer (org_[0-9a-f]{32})\.([0-9a-f]{64})", authorization)
    if match:
        tenant, signature = match.groups()
        key = os.environ["WORKSPACE_KEY"].encode()
        if key and secrets.compare_digest(
            hmac.digest(key, tenant.encode(), "sha256").hex(), signature
        ):
            return tenant
    raise HTTPException(401, "Commerce demo key required")


client = httpx.Client(trust_env=False, timeout=5)


def call(target, order, timeout=5):
    with tracer.start_as_current_span(
        "POST " + target, kind=trace.SpanKind.CLIENT, attributes={"server.address": target}
    ) as span:
        headers = {}
        propagate.inject(headers)
        try:
            response = client.post(
                f"http://{target}:8080/run",
                headers=headers,
                json=order.model_dump(mode="json"),
                timeout=timeout,
            )
        except httpx.TimeoutException:
            raise Failure(504, target + "_timeout") from None
        except httpx.HTTPError:
            raise Failure(502, target + "_unavailable") from None
        span.set_attribute("http.response.status_code", response.status_code)
        if response.is_error:
            try:
                reason = response.json()["error"]
            except (KeyError, ValueError):
                reason = target + "_error"
            raise Failure(response.status_code, reason)
        return response.json()


def inventory(order):
    with psycopg.connect() as db:
        available, price = db.execute(
            "SELECT available,price_cents FROM inventory WHERE sku=%s", (order.sku,)
        ).fetchone()
    if order.quantity > available:
        raise Failure(409, "insufficient_stock")
    emit(order, "stock_checked", sku=order.sku, available=available)
    return {"subtotal": price * order.quantity}


def shipping(order):
    if order.fault == "INC-002":
        time.sleep(0.7)
    if order.fault == "INC-006":
        emit(order, "quote_returned", schema="v2")
        return {"shipping_fee": 300}
    emit(order, "quote_returned", schema="v1")
    return {"cents": 300}


def payment(order):
    if order.fault == "INC-009" and order.version == "v18":
        # A request-local deployment simulation, never the shared database pool.
        with ConnectionPool(min_size=1, max_size=1, open=False) as pool:
            pool.wait(timeout=4)
            with pool.connection():
                with tracer.start_as_current_span("db.acquire") as span:
                    try:
                        with pool.connection(timeout=0.1):
                            pass
                    except PoolTimeout:
                        stats = pool.get_stats()
                        span.set_attributes(
                            {
                                "tenant": order.tenant,
                                "order_id": str(order.id),
                                "error.type": "db.connection.timeout",
                                "clientops.pool_limit": stats["pool_max"],
                                "clientops.pool_in_use": stats["pool_size"]
                                - stats["pool_available"],
                            }
                        )
                        emit(order, "connection_wait_timeout", pool_size=1, available=0)
                        raise Failure(500, "payment_pool_timeout") from None

    # A dropped acknowledgement after commit makes the caller retry.
    key = str(order.id)
    if order.fault == "INC-005":
        key += f"-attempt-{order.attempt}"
    with psycopg.connect() as db:
        db.execute(
            """INSERT INTO payments(tenant,order_id,charge_key,amount_cents)
            VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (order.tenant, order.id, key, order.amount),
        )
        count = db.execute(
            "SELECT count(*) FROM payments WHERE tenant=%s AND order_id=%s",
            (order.tenant, order.id),
        ).fetchone()[0]
    emit(order, "payment_recorded", attempt=order.attempt, charge_key=key, count=count)
    if order.fault == "INC-005" and order.attempt == 1:
        raise Failure(503, "payment_ack_lost")
    return {"charges": count}


def checkout(order):
    region = os.environ.get("CHECKOUT_REGION")
    if order.version == "v18" and order.fault == "INC-001":
        region = None
    flag = order.version == "v18" and order.fault == "INC-004"
    emit(order, "release_config", region=region or "missing", express_checkout=flag)
    if not region:
        raise Failure(500, "missing_CHECKOUT_REGION")
    if order.fault == "INC-008":
        raise Failure(500, "checkout_error")
    if flag:
        raise Failure(409, "express_checkout_without_carrier")
    if order.fault == "INC-007" and order.tenant == "north":
        emit(order, "merchant_settings", shipping_enabled=False)
        raise Failure(403, "merchant_shipping_disabled")
    if order.fault == "INC-003":
        # A dedicated one-slot pool keeps exhaustion local to this order.
        with ConnectionPool(min_size=1, max_size=1, open=False) as pool:
            pool.wait(timeout=4)
            with pool.connection():
                try:
                    with pool.connection(timeout=0.1):
                        pass
                except PoolTimeout:
                    emit(order, "connection_wait_timeout", pool_size=1, available=0)
                    raise Failure(503, "pool_exhausted") from None
    stock = call("inventory", order)
    quote = call("shipping", order, timeout=0.2 if order.fault == "INC-002" else 4)
    if "cents" not in quote:
        emit(order, "quote_schema_mismatch", expected="cents", received=next(iter(quote)))
        raise Failure(502, "invalid_quote")
    order.amount = stock["subtotal"] + quote["cents"]
    try:
        paid = call("payment", order)
    except Failure as exc:
        if exc.reason != "payment_ack_lost":
            raise
        emit(order, "retry_payment", cause=exc.reason)
        order.attempt += 1
        paid = call("payment", order)
    if paid["charges"] != 1:
        raise Failure(409, "duplicate_charge")
    return {"total_cents": order.amount, "currency": "INR"}


if SERVICE == "gateway":
    app.mount("/static", StaticFiles(directory="static"), name="static")

    @app.get("/", include_in_schema=False)
    def lab():
        return FileResponse(
            "static/index.html",
            headers={
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                "Referrer-Policy": "no-referrer",
            },
        )

    @app.post("/checkout")
    def submit(cart: Cart, tenant: str = Depends(authenticate)):
        order = Order(tenant=tenant, **cart.model_dump())
        with operation(order) as obs:
            with psycopg.connect() as db:
                created = db.execute(
                    """INSERT INTO orders(tenant,id,sku,quantity,version,revision,trace_id)
                    VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
                    (
                        tenant,
                        order.id,
                        order.sku,
                        order.quantity,
                        order.version,
                        REVISION,
                        ids()["trace_id"],
                    ),
                ).fetchone()
            if not created:
                obs["status"] = 409
                raise HTTPException(409, "Order ID already submitted")
            emit(order, "checkout_requested", sku=order.sku, quantity=order.quantity)
            try:
                body = call("checkout", order, timeout=15)
                status = 201
            except Failure as exc:
                status = exc.status
                body = {"error": exc.reason}
            state = "confirmed" if status == 201 else "failed"
            obs["status"] = status
            emit(order, state, http_status=status)
            with psycopg.connect() as db:
                db.execute(
                    """UPDATE orders SET status=%s,result=%s,http_status=%s
                        WHERE tenant=%s AND id=%s""",
                    (state, Jsonb(body), status, tenant, order.id),
                )
            return JSONResponse(
                dict(id=str(order.id), trace_id=ids()["trace_id"], status=state, **body),
                status_code=status,
            )

    @app.get("/orders/{order_id}")
    def evidence(order_id: UUID, tenant: str = Depends(authenticate)):
        args = (tenant, order_id)
        with psycopg.connect(row_factory=dict_row) as db:
            doc = db.execute("SELECT * FROM orders WHERE tenant=%s AND id=%s", args).fetchone()
            if not doc:
                raise HTTPException(404, "Order not found")
            doc["payments"] = db.execute(
                "SELECT id,charge_key,amount_cents,created_at FROM payments WHERE tenant=%s AND order_id=%s ORDER BY created_at",
                args,
            ).fetchall()
            doc["events"] = db.execute(
                "SELECT seq,service,trace_id,span_id,event,attributes,at FROM events WHERE tenant=%s AND order_id=%s ORDER BY seq",
                args,
            ).fetchall()
            return doc
else:
    handler = {
        "checkout": checkout,
        "inventory": inventory,
        "payment": payment,
        "shipping": shipping,
    }[SERVICE]

    @app.post("/run")
    def run(order: Order, traceparent: str = Header()):
        with operation(order, {"traceparent": traceparent}) as obs:
            try:
                result = handler(order)
                obs["status"] = 200
                return result
            except Failure as exc:
                obs["status"] = exc.status
                emit(order, "error", reason=exc.reason, http_status=exc.status)
                return JSONResponse({"error": exc.reason}, status_code=exc.status)
