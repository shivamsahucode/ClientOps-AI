from .models import Evidence, Report, Review

FAILURES = {
    "missing_CHECKOUT_REGION": (
        "The checkout region was missing.",
        "Verify CHECKOUT_REGION for this release.",
    ),
    "shipping_timeout": (
        "The shipping quote timed out.",
        "Compare shipping latency with the checkout timeout.",
    ),
    "pool_exhausted": (
        "Checkout exhausted its database connection pool.",
        "Inspect pool capacity and held connections.",
    ),
    "express_checkout_without_carrier": (
        "Express checkout lacked a carrier.",
        "Review the carrier and express checkout flags.",
    ),
    "duplicate_charge": (
        "Checkout detected duplicate charges.",
        "Reconcile payment records and retry keys before retrying.",
    ),
    "invalid_quote": (
        "Checkout rejected the shipping quote format.",
        "Compare the shipping response with the expected quote schema.",
    ),
    "merchant_shipping_disabled": (
        "Shipping was disabled for this merchant.",
        "Verify merchant shipping settings.",
    ),
}


def rule(evidence: list[Evidence]) -> Review:
    signals = {row.signal: row.id for row in evidence}
    if any(
        ":obs:" in r.id
        and r.signal == "trace"
        or r.signal.startswith("log_")
        or r.signal == "config"
        for r in evidence
    ):
        for reason, (detail, check) in FAILURES.items():
            required = ("trace", "span_" + reason, "log_" + reason)
            if (
                all(k in signals for k in required)
                and len([k for k in signals if k.startswith(("span_", "log_"))]) == 2
            ):
                return Review(
                    verdict="checkout_failure",
                    evidence_ids=[signals[k] for k in required],
                    reason="Tempo and Loki agree on this request. " + detail,
                    next_check=check
                    + (
                        " Review the linked GitHub changes before attributing cause."
                        if "github_code" in signals
                        else ""
                    ),
                )
        return Review(
            verdict="insufficient_evidence",
            evidence_ids=list(signals.values()),
            reason="No matching checkout error was confirmed by both Tempo and Loki.",
            next_check="Check trace coverage, log ingestion and the checkout span.",
        )
    release = ("version_delta", "config_trace", "config_change")
    dependency = ("both_versions", "shared_timeout")
    if all(x in signals for x in release) and not any(x in signals for x in dependency):
        return Review(
            verdict="release_config",
            evidence_ids=[signals[x] for x in release],
            reason="Only the new version fails and the trace and rollout agree on missing configuration.",
            next_check="Confirm CHECKOUT_REGION in the approved release configuration.",
        )
    if all(x in signals for x in dependency) and not any(x in signals for x in release):
        return Review(
            verdict="shared_dependency",
            evidence_ids=[signals[x] for x in dependency],
            reason="Both versions fail at the shipping quote call; rollout timing alone is not causal.",
            next_check="Ask the shipping service owner to check dependency latency and errors.",
        )
    return Review(
        verdict="insufficient_evidence",
        evidence_ids=[row.id for row in evidence],
        reason="The available signals do not establish one cause.",
        next_check="Collect comparable per-version error rates and one representative failing trace.",
    )


def propose(evidence: list[Evidence]) -> Review:
    # Triage submits a provisional deploy hypothesis. It cannot issue the review.
    if any(r.signal in {"trace", "config"} or r.signal.startswith("log_") for r in evidence):
        return rule(evidence)
    marker = next((r.id for r in evidence if r.source == "deploy"), None)
    if marker:
        return Review(
            verdict="release_config",
            evidence_ids=[marker],
            reason="The ticket and release record put the rollout in the incident window.",
            next_check="Compare versions and check traces before attributing the incident.",
        )
    return rule(evidence)


def report(review: Review) -> Report:
    notes = {
        "checkout_failure": "We confirmed a failure on the reported request and are checking its impact.",
        "release_config": "The first signals point to configuration in the new checkout version.",
        "shared_dependency": "Failures affect both versions and point to the shipping quote dependency.",
        "insufficient_evidence": "We have not confirmed what caused the checkout errors.",
    }
    return Report(
        internal=f"{review.reason} Evidence: {', '.join(review.evidence_ids) or 'none'}. Next: {review.next_check}",
        customer_draft=f"We are investigating checkout errors. {notes[review.verdict]} "
        "No fix has been verified yet. We will share an update after the next check.",
    )
