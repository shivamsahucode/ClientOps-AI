import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Evidence:
    id: str
    source: str
    signal: str
    detail: str


CASES = ("release", "dependency", "thin")
TICKET = "Checkout errors began after the deploy. Please investigate."
_FIXTURES = {
    "release": (
        ("obs", "version_delta", "v18: 18/100 failed. v17: 0/100 failed during the same window."),
        (
            "obs",
            "config_trace",
            "Failing v18 trace records missing CHECKOUT_REGION before any dependency call.",
        ),
        ("deploy", "config_change", "v18 rollout removed CHECKOUT_REGION from its environment."),
    ),
    "dependency": (
        ("obs", "both_versions", "v18: 19/100 failed. v17: 18/100 failed during the same window."),
        (
            "obs",
            "shared_timeout",
            "Failing v17 and v18 traces both time out waiting for the shipping quote.",
        ),
        ("deploy", "release_marker", "v18 rollout coincided with the reported symptom."),
    ),
    "thin": (
        (
            "obs",
            "aggregate",
            "Checkout has 30 aggregate failures. No version breakdown or failing trace.",
        ),
        ("deploy", "release_marker", "v18 rollout coincided with the reported symptom."),
    ),
}


def read_fixture(tenant: str, scenario: str, source: str) -> list[Evidence]:
    if (
        not re.fullmatch(r"north|south|org_[0-9a-f]{32}", tenant)
        or scenario not in CASES
        or source not in {"obs", "deploy"}
    ):
        raise ValueError("Invalid fixture scope")
    return [
        Evidence(f"{tenant}:{source}:{i}", group, signal, detail)
        for i, (group, signal, detail) in enumerate(_FIXTURES[scenario])
        if group == source
    ]
