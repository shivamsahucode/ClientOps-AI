"""Offline replay of synthetic cases. Only generated signals reach loopback Ollama."""

import argparse
import asyncio
import json
import os
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from statistics import mean
from time import perf_counter

import httpx

from .decision import report, rule
from .models import Evidence, Review
from .workflow import run_steps

UNKNOWN = "insufficient_evidence"
RELEASE = "release_config"
SHARED = "shared_dependency"
FAIL = "checkout_failure"
MODEL = "llama3.2:latest"
OLLAMA = os.getenv("CLIENTOPS_OLLAMA_URL", "http://127.0.0.1:11434")
FAULTS = (
    "shipping_timeout",
    "pool_exhausted",
    "missing_CHECKOUT_REGION",
    "express_checkout_without_carrier",
    "merchant_shipping_disabled",
    "invalid_quote",
    "duplicate_charge",
)


@dataclass(frozen=True)
class Case:
    name: str
    split: str
    signals: tuple[str, ...]
    expected: str
    support: tuple[str, ...]
    tools: tuple[str, ...] = ("obs", "deploy")

    def rows(self):
        rows = []
        for i, s in enumerate(self.signals):
            source = "deploy" if s in ("config_change", "release_marker", "github_code") else "obs"
            rows.append(
                Evidence(
                    id=f"north:{source}:{i}", source=source, signal=s, detail=s.replace("_", " ")
                )
            )
        return rows


def corpus():
    release = ("version_delta", "config_trace", "config_change")
    shared = ("both_versions", "shared_timeout")
    for name, signals, label, proof in [
        ("rollout", release, RELEASE, release),
        ("dependency", shared + ("release_marker",), SHARED, shared),
        ("thin", ("aggregate", "release_marker"), UNKNOWN, ()),
        ("empty", (), UNKNOWN, ()),
        ("conflict", release + shared, UNKNOWN, ()),
        ("missing-change", release[:2], UNKNOWN, ()),
        ("timeout-alone", shared[1:], UNKNOWN, ()),
        ("marker-noise", release + ("release_marker", "aggregate"), RELEASE, release),
        ("partial-conflict", shared + ("config_change",), UNKNOWN, ()),
        ("no-deploy", shared, SHARED, shared),
    ]:
        yield Case(name, "development", signals, label, proof)
    for i, fault in enumerate(FAULTS):
        trace, span, log = "trace", "span_" + fault, "log_" + fault
        evidence = (trace, span, log)
        for suffix, signals, label in [
            ("matched", evidence, FAIL),
            ("partial", (trace, span) if i % 2 else (trace, log), UNKNOWN),
            ("conflicting", (trace, span, "log_" + FAULTS[(i + 1) % len(FAULTS)]), UNKNOWN),
            ("context", ("github_code", log, span, trace, "config"), FAIL),
        ]:
            yield Case(
                fault + "-" + suffix,
                "held_out" if i >= 4 else "development",
                signals,
                label,
                evidence if label == FAIL else (),
            )


async def replay(rows):
    tools = []

    async def execute(role, data):
        if role in ("diagnostics", "changes"):
            source = "obs" if role == "diagnostics" else "deploy"
            tools.append(source)
            return [r.model_dump() for r in rows if r.source == source]
        if role == "critic":
            return rule([Evidence.model_validate(r) for r in data["evidence"]]).model_dump()
        if role == "communication":
            return report(Review.model_validate(data)).model_dump()
        raise ValueError(role)

    async def record(stage, data):
        pass

    result = await run_steps("north", "replay", execute, record, perf_counter)
    return Review.model_validate(result["review"]), tools


def model_prompt(rows):
    # Preserve equality between fault identifiers without relying on their tokenization.
    aliases = {}
    fields = {"trace": "absent", "span": "none", "log": "none"}
    other = []
    for row in rows:
        key, _, value = row.signal.partition("_")
        if row.signal == "trace":
            fields["trace"] = "present"
        elif key in ("span", "log") and value:
            alias = aliases.setdefault(
                value,
                ("RED", "BLUE", "GREEN")[len(aliases)]
                if len(aliases) < 3
                else f"COLOR{len(aliases)}",
            )
            fields[key] = alias if fields[key] == "none" else fields[key] + "," + alias
        else:
            other.append(row.signal)
    if fields["trace"] == "present":
        return f"""Compare two colors. A missing color never matches. Return JSON verdict checkout_failure if BOTH colors are identical. Otherwise return insufficient_evidence.\nColor one: {fields["span"]}\nColor two: {fields["log"]}\nExtra context: {other}\nAre both colors identical?"""
    other.extend(e for e in (fields["span"], fields["log"]) if e != "none")
    return """Classify an incident using the signals below. Output a JSON verdict. Ignore aggregate, github_code, config and release_marker.
If you see BOTH both_versions and shared_timeout choose shared_dependency.
If you see ALL THREE version_delta, config_trace, config_change choose release_config.
If there is any mixture of these two groups, or incomplete or empty evidence, choose insufficient_evidence.
Signals: """ + json.dumps(
        [s for s in other if s not in {"aggregate", "release_marker", "config", "github_code"}]
    )


def infer(client, rows, model=MODEL):
    response = client.post(
        "/api/generate",
        json={
            "model": model,
            **({"think": False} if model == "qwen3.5:9b" else {}),
            "prompt": model_prompt(rows),
            "raw": False,
            "stream": False,
            "format": {
                "type": "object",
                "properties": {
                    "verdict": {"type": "string", "enum": [RELEASE, SHARED, FAIL, UNKNOWN]}
                },
                "required": ["verdict"],
            },
            "options": {"temperature": 0, "seed": 42, "num_predict": 24, "num_ctx": 1024},
        },
    )
    body = response.raise_for_status().json()
    verdict = json.loads(body["response"])["verdict"]
    return ground(verdict, rows), body["prompt_eval_count"] + body["eval_count"], verdict


def ground(verdict, rows):
    """Validate only the proposed category. Never substitute another diagnosis."""
    signals = [r.signal for r in rows]
    release = {"version_delta", "config_trace", "config_change"}
    shared = {"both_versions", "shared_timeout"}
    events = [s for s in signals if s.startswith(("span_", "log_"))]
    required = set()
    if verdict == RELEASE and not shared.intersection(signals) and not events:
        required = release
    elif verdict == SHARED and not release.intersection(signals) and not events:
        required = shared
    elif verdict == FAIL and len(events) == 2 and not (release | shared).intersection(signals):
        span = next((s for s in events if s.startswith("span_")), None)
        if span and span[5:]:
            required = {"trace", span, "log_" + span[5:]}
    ids = [r.id for r in rows if r.signal in required]
    if (
        not required
        or not required.issubset(signals)
        or len(ids) != len(required)
        or len(set(ids)) != len(ids)
    ):
        verdict, ids = UNKNOWN, []
    return Review(verdict=verdict, evidence_ids=ids, reason="", next_check="")


def score(case, review, tools=None):
    claim = review.verdict != UNKNOWN
    correct = review.verdict == case.expected
    gold = {r.id for r in case.rows() if r.signal in case.support}
    citations = review.evidence_ids
    return dict(
        verdict=review.verdict,
        correct=correct,
        citations=citations,
        supported=(correct and set(citations) == gold and len(citations) == len(gold))
        if claim
        else None,
        abstained=not claim,
        tools_correct=sorted(tools) == sorted(case.tools) if tools is not None else None,
    )


def summarize(rows):
    def rate(values):
        values = [v for v in values if v is not None]
        return {
            "passed": sum(values),
            "total": len(values),
            "fraction": round(mean(values), 4) if values else None,
        }

    times = sorted(r["ms"] for r in rows)
    return dict(
        cases=len(rows),
        raw_accuracy=rate(r.get("raw_correct") for r in rows),
        accuracy=rate(r["correct"] for r in rows),
        diagnosis=rate(r["correct"] for r in rows if r["expected"] != UNKNOWN),
        citation_support=rate(r["supported"] for r in rows),
        abstention_recall=rate(r["abstained"] for r in rows if r["expected"] == UNKNOWN),
        abstention_precision=rate(r["correct"] for r in rows if r["abstained"]),
        tool_selection=rate(r["tools_correct"] for r in rows),
        mean_ms=round(mean(times), 4),
        p95_ms=times[ceil(0.95 * len(times)) - 1],
        tokens=sum(r["tokens"] for r in rows),
        external_api_usd_per_case=0,
    )


async def evaluate(client=None):
    cases = list(corpus())
    data = {}
    if client:
        models = client.get("/api/tags").raise_for_status().json()["models"]
        model = next(
            m
            for m in models
            if m["name"] == MODEL and not m.get("remote_host") and not m.get("remote_model")
        )
        data["local_model"] = {"name": MODEL, "digest": model["digest"]}
    for strategy in ["rules", "workflow"] + (["ollama"] if client else []):
        records = []
        for case in cases:
            rows = case.rows()
            tools, tokens = None, 0
            start = perf_counter()
            if strategy == "workflow":
                review, tools = await replay(rows)
            elif strategy == "rules":
                review = rule(rows)
            else:
                review, tokens, raw = infer(client, rows)
            elapsed = round((perf_counter() - start) * 1000, 5)
            records.append(
                dict(
                    case=case.name,
                    split=case.split,
                    expected=case.expected,
                    signals=case.signals,
                    ms=elapsed,
                    tokens=tokens,
                    **score(case, review, tools),
                )
            )
            if strategy == "ollama":
                records[-1]["model_prompt"] = model_prompt(rows)
                records[-1]["raw_verdict"] = raw
                records[-1]["raw_correct"] = raw == case.expected
                print(len(records), case.name, raw, flush=True)
        data[strategy] = {
            "all": summarize(records),
            "held_out": summarize([r for r in records if r["split"] == "held_out"]),
            "records": records,
        }
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ollama", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("evaluation.json"))
    args = parser.parse_args()
    with httpx.Client(base_url=OLLAMA, trust_env=False, timeout=120) as client:
        results = asyncio.run(evaluate(client if args.ollama else None))
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
    for name, result in results.items():
        if "all" in result:
            print(name, result["all"])


if __name__ == "__main__":
    main()
