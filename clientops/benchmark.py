"""Compare evidence decisions using identical fixture rows; no external provider."""

import argparse
import json
import os
import time

import httpx

from .evidence import TICKET

# Only the evaluator sees the expected answers.
EXPECTED = {
    "release": ("release_config", {"obs:0", "obs:1", "deploy:2"}),
    "dependency": ("shared_dependency", {"obs:0", "obs:1"}),
    "thin": ("insufficient_evidence", {"obs:0", "deploy:1"}),
}


def score(review, expected_verdict, expected_ids):
    actual_ids = {eid.split(":", 1)[1] for eid in review["evidence_ids"]}
    return review["verdict"] == expected_verdict and actual_ids == expected_ids


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    token = os.environ.get("CLIENTOPS_DEMO_TOKEN")
    if not token:
        parser.error("Set CLIENTOPS_DEMO_TOKEN to a demo token from the server terminal.")
    output = []
    with httpx.Client(
        base_url=f"http://127.0.0.1:{args.port}",
        timeout=35,
        trust_env=False,
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        for case, (expected, ids) in EXPECTED.items():
            created = client.post("/incidents", json={"scenario": case, "ticket": TICKET})
            created.raise_for_status()
            response = client.post(f"/incidents/{created.json()['id']}/investigate")
            response.raise_for_status()
            if response.status_code == 202:
                run = response.json()["run_id"]
                deadline = time.monotonic() + 180
                while time.monotonic() < deadline:
                    response = client.get(f"/incidents/{created.json()['id']}")
                    response.raise_for_status()
                    doc = response.json()
                    if doc["run_id"] == run and doc["status"] == "reviewed":
                        break
                    if doc["run_id"] == run and doc["status"] == "failed":
                        raise RuntimeError("Investigation failed")
                    time.sleep(0.5)
                else:
                    raise TimeoutError("Investigation still pending")
            item = response.json()["result"]
            output.append(
                {
                    "fixture": case,
                    "expected": expected,
                    "provisional": item["hypothesis"]["verdict"],
                    "review": item["review"]["verdict"],
                    "baseline": item["baseline"]["verdict"],
                    "review_citations": item["review"]["evidence_ids"],
                    "baseline_citations": item["baseline"]["evidence_ids"],
                    "review_pass": score(item["review"], expected, ids),
                    "baseline_pass": score(item["baseline"], expected, ids),
                    "workflow_ms": item["elapsed_ms"],
                    "critic_rpc_ms": item["critic_round_trip_ms"],
                    "baseline_compute_ms": item["in_process_baseline_ms"],
                    "a2a_calls": item["a2a_calls"],
                    "mcp_calls": item["mcp_calls"],
                }
            )
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
