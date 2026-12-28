"""Correlate retained evidence without treating proximity as proof of cause."""

from datetime import datetime, timezone

from sqlalchemy import text

SECOND = 10**9


def context(db, args, alert, target):
    params = dict(**args, target=target, case=alert["case_id"])
    impact = (
        db.execute(
            text("""
        SELECT count(DISTINCT x.trace_id) AS requests,
            count(DISTINCT x.trace_id) FILTER (WHERE x.failed) AS failed
        FROM services s JOIN telemetry_samples x ON x.tenant=s.tenant AND x.service_id=s.id
        WHERE s.tenant=:t AND s.application_id=:a AND s.environment=:e
        AND lower(s.name)=lower(:target) AND x.signal='traces'
        AND x.received_at BETWEEN :seen - interval '10 minutes' AND :seen + interval '2 minutes'
        """),
            params,
        )
        .mappings()
        .one()
    )
    history = (
        db.execute(
            text("""
        SELECT a.case_id, a.service, a.last_seen, a.source, i.ticket, a.resolved_at,
            coalesce(a.trace_id=:trace,false) AS linked
        FROM alerts a JOIN incidents i ON i.tenant=a.tenant AND i.id=a.case_id
        WHERE a.tenant=:t AND a.application_id=:a AND a.environment=:e AND a.case_id<>:case
        AND ((a.trace_id=:trace AND a.source IN ('support','webhook')) OR
        (lower(a.service) IN (lower(:target),lower(:service)) AND a.last_seen<:seen
         AND a.trace_id IS DISTINCT FROM :trace AND a.last_seen>=:seen - interval '30 days'))
        ORDER BY linked DESC,a.last_seen DESC LIMIT 8"""),
            params,
        )
        .mappings()
        .all()
    )
    signals = (
        db.execute(
            text("""
        SELECT x.detail FROM services s JOIN telemetry_samples x ON x.tenant=s.tenant AND x.service_id=s.id
        WHERE s.tenant=:t AND s.application_id=:a AND s.environment=:e AND lower(s.name)=lower(:target)
        AND ((x.signal='logs' AND x.detail ? 'repository') OR
        (x.signal='metrics' AND x.detail->>'name' IN
        ('system.cpu.utilization','system.memory.utilization','db.client.connection.pending_requests',
         'db.client.connection.wait_time','db.client.connection.timeouts','db.client.operation.duration')))
        ORDER BY x.seq DESC LIMIT 5000"""),
            params,
        )
        .scalars()
        .all()
    )
    return dict(impact=dict(impact), history=[dict(h) for h in history], signals=signals)


def correlate(report, rows, alert, target, impact, history, signals):
    timeline = set()
    hypotheses = []
    warnings = []
    edges = set()

    def event(ns, label):
        if ns > 0:
            timeline.add((ns, label))

    def hypothesis(title, evidence, check):
        hypotheses.append(dict(title=title, evidence=evidence, check=check))

    event(int(alert["last_seen"].timestamp() * SECOND), "Alert last received · " + alert["service"])
    for item in history:
        if item["linked"]:
            event(int(item["last_seen"].timestamp() * SECOND), "Linked report · " + item["service"])
    spans = {(r["trace_id"], r["detail"]["span"]): r for r in rows if r["signal"] == "traces"}
    services = sorted({r["service"] for r in spans.values() if r["failed"]})
    focus = []
    for row in rows:
        d = row["detail"]
        name = row["service"]
        ns = int(d.get("time_ns", 0))
        if row["signal"] == "logs":
            if row["failed"]:
                event(ns, f"{name} · error log")
            continue
        parent = spans.get((row["trace_id"], d.get("parent")))
        if parent and parent["service"] != name:
            edges.add((parent["service"], name))
        if not row["failed"]:
            continue
        status = (
            "DB connection timeout"
            if d.get("db_timeout")
            else "HTTP " + str(d["http"])
            if "http" in d
            else "failed span"
        )
        event(ns, f"{name} · {status} · {d['span']}")
        if name.lower() == target.lower() and ns:
            focus.append(d)
    anchor = min(
        (int(d["time_ns"]) for d in focus), default=int(alert["last_seen"].timestamp() * SECOND)
    )
    commits = {d["commit"] for d in focus if d.get("commit")}
    deployments = {d["deployed_ns"] for d in focus if d.get("deployed_ns")}
    for ns in deployments:
        event(ns, f"{target} · deployment reported by exporter")
        if ns > anchor:
            warnings.append("Exporter deployment follows the failure. Check clock skew.")
    if len(commits) > 1 or len(deployments) > 1:
        warnings.append("Failed spans report different releases for the target service.")
    for d in focus:
        if d.get("pool_limit") and "pool_in_use" in d and d["pool_in_use"] != d["pool_limit"]:
            warnings.append(
                "Pool usage differs from the limit at timeout. Exhaustion is unconfirmed."
            )
    metrics = {}
    releases = {}
    for d in signals:
        ns = int(d["time_ns"])
        if not ns or ns > anchor:
            continue
        if "repository" in d and anchor - ns <= 3600 * SECOND:
            repo = d["repository"]
            if repo not in releases or ns > int(releases[repo]["time_ns"]):
                releases[repo] = d
        elif "name" in d and anchor - ns <= 300 * SECOND and "value" in d:
            key = d["name"]
            if key not in metrics or ns > metrics[key][0]:
                metrics[key] = (ns, d["value"])
    for repo, d in releases.items():
        sha = d["commit"]
        event(int(d["time_ns"]), f"GitHub deployment · {repo} · {sha[:12]}")
        if commits and sha not in commits:
            warnings.append(
                f"{repo} deployment differs from the failing revision. Check rollout state."
            )
        elif commits and report["candidate"]:
            hypothesis(
                "Possible release regression",
                f"GitHub deployment matches failing revision {sha[:12]} within one hour.",
                "Compare errors across revisions and review the deployed diff.",
            )
    for key, (ns, value) in sorted(metrics.items()):
        event(ns, f"{target} · {key} = {value:g}")
        if key.startswith("system.") and 0.9 <= value <= 1:
            hypothesis(
                "Possible resource saturation",
                f"{key} reached {value:.1%} within five minutes.",
                "Compare sustained utilization with a healthy baseline.",
            )
        if key == "db.client.connection.pending_requests" and value > 0:
            hypothesis(
                "Connection contention",
                f"{value:g} requests waiting for connections.",
                "Check slow queries and long-held connections.",
            )
    cause = report["root_cause"]
    if cause and cause["probable"] and not warnings:
        hypothesis(cause["probable"], cause["steps"][-1]["observation"], cause["check"])
    if any(d.get("db_timeout") for d in focus):
        hypothesis(
            "Slow database or connection path",
            "A connection attempt timed out. This alone cannot distinguish network delay from database load.",
            "Inspect query latency, locks and network errors.",
        )
    for service in report["services"]:
        if service["failures"] and (not report["candidate"] or service["name"] == target):
            hypothesis(
                "Failure in " + service["name"],
                f"{service['failures']} failed spans and {service['exceptions']} exception spans.",
                "Inspect the first exception and downstream calls.",
            )
    if warnings and cause:
        cause["probable"] = None
        cause["check"] = "Resolve conflicting measurements before attributing cause."
    if not report["exact"]:
        warnings.append("Nearby observations may come from unrelated requests.")
    ordered = sorted(timeline)
    return dict(
        impact=impact,
        services=services,
        edges=sorted(edges),
        history=history,
        hypotheses=hypotheses[:10],
        warnings=sorted(set(warnings)),
        revisions=sorted(commits),
        releases=list(releases.values()),
        omitted=max(0, len(ordered) - 40),
        timeline=[
            dict(
                at=datetime.fromtimestamp(ns / SECOND, timezone.utc).isoformat(
                    timespec="milliseconds"
                ),
                label=label,
            )
            for ns, label in (ordered[:20] + ordered[-20:] if len(ordered) > 40 else ordered)
        ],
    )
