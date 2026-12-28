"""Read-only investigation of scoped, retained OpenTelemetry evidence."""

from sqlalchemy import text

from .correlation import context, correlate


def root_cause(spans, leaves):
    """Follow one unambiguous failing branch back to its request."""
    if len(leaves) != 1:
        return None
    trace, sid = next(iter(leaves))
    path = []
    while sid:
        row = spans.get((trace, sid))
        if not row or not row["failed"]:
            break
        path.append(row)
        sid = row["detail"].get("parent")

    steps = []

    def add(row, observation):
        steps.append(
            dict(service=row["service"], span=row["detail"]["span"], observation=observation)
        )

    # An HTTP error can propagate through several client and server spans.
    origin = next((r for r in path if r["detail"].get("http", 0) >= 500), None)
    for row in reversed(path):
        detail = row["detail"]
        operation = detail.get("operation")
        if operation == "checkout":
            add(row, "Checkout failed")
        if row is origin:
            api = "Payment API" if operation == "payment" else "API"
            add(row, f"{api} returned HTTP {detail['http']}")
        if detail.get("db_timeout"):
            add(row, "Database connection timed out")

    leaf = path[0]
    data = leaf["detail"]
    limit = data.get("pool_limit")
    probable = None
    check = "Check the failing span and its downstream dependencies."
    if data.get("db_timeout"):
        check = "Compare pool usage with its limit at the time of the timeout."
        if limit and data.get("pool_in_use") == limit:
            add(leaf, f"Connection pool exhausted ({limit}/{limit} in use)")
            probable = "Connection pool exhaustion"
            check = "Check for long-held connections, traffic spikes and recent pool changes."
            previous = data.get("previous_pool_limit")
            deployed = data.get("deployed_ns")
            if previous and previous > limit and deployed:
                age = int(data["time_ns"]) - deployed
                if 0 <= age <= 3600 * 10**9:
                    add(
                        leaf,
                        f"Deployment {age // 60000000000} min earlier reduced the pool limit from {previous} to {limit}",
                    )
                    probable = "Reduced connection pool capacity after deployment"
                    check = (
                        "Compare pool wait times and request volume before and after deployment."
                    )
    contract = data.get("contract")
    if contract and not data.get("db_timeout"):
        label, statuses = {
            "session_seconds": ("Session lifetime (seconds)", {401, 403}),
            "stock_delta": ("Stock change (units)", {409, 500}),
            "timeout_ms": ("Reservation timeout (ms)", {504, 408}),
        }[contract["kind"]]
        if data.get("http") in statuses:
            add(leaf, f"{label} observed {contract['actual']}, expected {contract['expected']}")
            probable = label + " differs from the declared contract"
            check = (
                "Confirm the expected value with the service owner and replay the failing request."
            )
    return dict(steps=steps, probable=probable, check=check) if steps else None


def analyze(rows, exact, truncated=False):
    # Export retries repeat the same span ID. Conflicting copies are ambiguous.
    spans = {}
    conflicts = False
    errors = set()
    for r in rows:
        if r["signal"] == "logs":
            if r["failed"]:
                errors.add(r["service"])
            continue
        key = (r["trace_id"], r["detail"]["span"])
        if key in spans and spans[key] != r:
            conflicts = True
        spans[key] = r
    failed = {key: r for key, r in spans.items() if r["failed"]}
    upstream = set()
    for trace, span in failed:
        seen = {(trace, span)}
        parent = (trace, failed[trace, span]["detail"].get("parent"))
        while parent in spans:
            if parent in seen:
                conflicts = True
                break
            seen.add(parent)
            if parent in failed:
                upstream.add(parent)
            parent = (trace, spans[parent]["detail"].get("parent"))
    leaves = sorted({r["service"] for k, r in failed.items() if k not in upstream})
    candidate = leaves[0] if exact and len(leaves) == 1 and not (conflicts or truncated) else None
    if truncated or conflicts:
        reason = "Evidence is incomplete or inconsistent. Inspect the original trace."
    elif not exact:
        reason = (
            "No trace ID. Nearby errors are context only. Obtain the affected request's trace ID."
        )
    elif len(leaves) > 1:
        reason = "Multiple failing branches. Compare their exceptions and downstream calls."
    elif candidate:
        reason = "Deepest observed failing service. Check its dependencies and recent changes before attributing cause."
    else:
        reason = "No failed spans retained for this trace. Check error logs and trace sampling."
    return dict(
        candidate=candidate,
        root_cause=root_cause(spans, failed.keys() - upstream) if candidate else None,
        reason=reason,
        exact=exact,
        truncated=truncated,
        spans=len(spans),
        failed=len(failed),
        log_services=sorted(errors),
        services=[
            dict(
                name=name,
                spans=sum(r["service"] == name for r in spans.values()),
                failures=sum(r["service"] == name for r in failed.values()),
                exceptions=sum(
                    r["service"] == name and bool(r["detail"].get("exception"))
                    for r in failed.values()
                ),
                codes=sorted(
                    {
                        r["detail"]["http"]
                        for r in failed.values()
                        if r["service"] == name and r["detail"].get("http", 0) >= 500
                    }
                ),
            )
            for name in sorted({r["service"] for r in rows})
        ],
    )


def investigate(db, tenant, alert):
    args = dict(
        t=tenant,
        a=alert["application_id"],
        e=alert["environment"],
        service=alert["service"],
        trace=alert["trace_id"],
        seen=alert["last_seen"],
    )
    exact = bool(args["trace"])
    scope = (
        "x.trace_id=:trace"
        if exact
        else """lower(s.name)=lower(:service) AND
        x.received_at BETWEEN :seen - interval '10 minutes' AND :seen + interval '2 minutes'"""
    )
    rows = (
        db.execute(
            text(
                """SELECT s.name AS service,x.trace_id,x.signal,x.failed,x.detail
        FROM services s JOIN telemetry_samples x ON x.tenant=s.tenant AND x.service_id=s.id
        WHERE s.tenant=:t AND s.application_id=:a AND s.environment=:e
        AND x.signal IN ('traces','logs') AND """
                + scope
                + " ORDER BY x.seq DESC LIMIT 501"
            ),
            args,
        )
        .mappings()
        .all()
    )
    report = analyze(rows[:500], exact, len(rows) > 500)
    target = report["candidate"] or args["service"]
    connections = (
        db.execute(
            text("""SELECT s.repositories,
        ARRAY(SELECT d.name FROM services d WHERE d.tenant=s.tenant AND d.application_id=s.application_id
        AND d.environment=s.environment AND d.id=ANY(s.dependencies) ORDER BY d.name) AS dependencies
        FROM services s WHERE s.tenant=:t AND s.application_id=:a AND s.environment=:e AND lower(s.name)=lower(:target)"""),
            dict(**args, target=target),
        )
        .mappings()
        .first()
    )
    report["analysis"] = correlate(
        report, rows[:500], alert, target, **context(db, args, alert, target)
    )
    return dict(**report, target=target, **(connections or dict(repositories=[], dependencies=[])))
