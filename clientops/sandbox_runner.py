"""Executed only inside the disposable container. Input is JSON on stdin."""

import dis
import json
import os
import sqlite3
import statistics
import subprocess
import sys
import time
from types import ModuleType
from unittest.mock import Mock
from uuid import UUID


def main():
    request = json.load(sys.stdin)
    if os.getuid() == 0 or os.listdir("/sys/class/net") != ["lo"]:
        raise RuntimeError("Unexpected sandbox")
    os.environ["CHECKOUT_REGION"] = "lab"
    telemetry = Mock(SERVICE="checkout", REVISION="sandbox")
    sys.modules["telemetry"] = telemetry
    app = ModuleType("checkout_under_test")
    sys.modules[app.__name__] = app
    exec(compile(request["source"], "commerce/app.py", "exec"), app.__dict__)
    sqlite3.register_adapter(UUID, str)
    db = sqlite3.connect(":memory:")
    db.execute("""CREATE TABLE payments(tenant,order_id,charge_key,amount_cents,
            UNIQUE(tenant,order_id,charge_key))""")

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return db.__exit__(*args)

        def execute(self, query, params):
            return db.execute(query.replace("%s", "?"), params)

    app.psycopg.connect = Connection

    def call(target, order, timeout=None):
        if target == "inventory":
            return {"subtotal": 1200}
        if target == "shipping":
            return app.shipping(order)
        if target == "payment":
            return app.payment(order)
        raise RuntimeError("Unexpected call")

    app.call = call

    def exercise(fault, version="v18"):
        tenant = "north" if fault == "INC-007" else test.get("tenant", "north")
        order = app.Order(tenant=tenant, fault=fault, version=version)
        try:
            result = app.checkout(order)
            outcome = "ok" if result == {"total_cents": 1500, "currency": "INR"} else "bad_total"
        except app.Failure as exc:
            outcome = exc.reason
        charges = db.execute(
            "SELECT count(*) FROM payments WHERE order_id=?", (str(order.id),)
        ).fetchone()[0]
        return [outcome, charges, order.attempt]

    test = request["test"]
    target = app.payment if test["fault"] == "INC-005" else app.checkout
    lines = {line for offset, line in dis.findlinestarts(target.__code__) if offset and line}
    hits = set()

    def trace(frame, event, arg):
        if frame.f_code is target.__code__ and event == "line":
            hits.add(frame.f_lineno)
        return trace

    unit = app.shipping(app.Order(tenant=test.get("tenant", "north"), fault="none")) == {
        "cents": 300
    }
    durations = []
    for _ in range(7):
        start = time.perf_counter_ns()
        exercise(test["fault"])
        durations.append(time.perf_counter_ns() - start)
    sys.settrace(trace)
    checks = {
        "legacy": exercise("none", "v17") == ["ok", 1, 1],
        "current": exercise("none") == ["ok", 1, 1],
        "missing_region": exercise("INC-001") == ["missing_CHECKOUT_REGION", 0, 1],
        "merchant_block": exercise("INC-007") == ["merchant_shipping_disabled", 0, 1],
    }
    observed = exercise(test["fault"])
    if test["fault"] == "INC-006":

        def rejected(value):
            app.shipping = lambda order: {"shipping_fee": value}
            return exercise("INC-006") == ["invalid_quote", 0, 1]

        checks["invalid_fees"] = all(rejected(v) for v in (-1, True, 1.5, "300", None))
        app.shipping = lambda order: {"unknown": 300}
        checks["reject_unknown"] = exercise("INC-006") == ["invalid_quote", 0, 1]
    sys.settrace(None)
    deps = subprocess.run(
        [sys.executable, "-I", "-m", "pip", "check"], capture_output=True, timeout=10
    )
    print(
        json.dumps(
            {
                "observed": observed,
                "unit": unit,
                "covered": len(hits & lines),
                "lines": len(lines),
                "ns": statistics.median(durations),
                "controls": checks,
                "dependencies": deps.returncode == 0,
                "regression": "passed" if observed == test["expected"] else "failed",
            }
        )
    )


if __name__ == "__main__":
    main()
