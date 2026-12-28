"""Evidence-gated local engineering agents. No checkout or remote mutations."""

import ast
import difflib
import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore
from uuid import uuid4

from .dbconfig import setting
from .github import github_key
from .quality import checkout_report, eligible

ROOT = Path(__file__).resolve().parents[1]
APP = "commerce/app.py"
# Only the reviewed lab source is executable, even if the GitHub repo changes.
WORKSPACE_DIGEST = "158837054c78a3765cbf60bc97c0fbfcb8b4041be16a71be6e650e7e7ef007cd"
WORKSPACE_DIGESTS = {
    WORKSPACE_DIGEST,
    "11d487173e2b0e770fa778bc82d5c9ac99538e10bb862a1f111ab1c940f3209d",
}
APP_DIGESTS = {
    *WORKSPACE_DIGESTS,
    "e79f2cbace055a3afde0a799659ead3a03e98dfb303971d0a76cc7f4ef8467d1",
}
SLOTS = BoundedSemaphore(2)
DOCKER = (
    str(
        Path(os.environ.get("ProgramFiles", "C:/Program Files"))
        / "Docker/Docker/resources/bin/docker.exe"
    )
    if os.name == "nt"
    else "docker"
)


@dataclass(frozen=True)
class Recipe:
    fault: str
    charges: int
    attempts: int
    old: str
    new: str
    function: str
    explanation: str


RECIPES = {
    "duplicate_charge": Recipe(
        "INC-005",
        2,
        2,
        '    if order.fault == "INC-005":\n        key += f"-attempt-{order.attempt}"\n',
        "",
        "payment",
        "Reuse the order ID as the charge key after an acknowledgement is lost. The retry must leave one charge.",
    ),
    "invalid_quote": Recipe(
        "INC-006",
        0,
        1,
        '    if "cents" not in quote:\n',
        '    fee = quote.get("shipping_fee")\n    if "cents" not in quote and type(fee) is int and fee >= 0:\n        quote = {"cents": fee}\n    if "cents" not in quote:\n',
        "checkout",
        "Normalize a nonnegative integer shipping_fee field to cents before checkout validates the quote. Keep legacy quotes and reject unknown schemas.",
    ),
}


class Unsupported(ValueError):
    pass


def digest(data):
    return hashlib.sha256(data.encode()).hexdigest()


def scope(doc, repo, tenant="north"):
    if doc["status"] != "reviewed" or not re.fullmatch("live:[0-9a-f]{32}", doc["scenario"]):
        raise Unsupported("A reviewed live investigation is required.")
    result = doc["result"]
    review = result["review"]
    rows = {r["signal"]: r for r in result["evidence"]}
    if review["verdict"] != "checkout_failure" or "github_code" not in rows:
        raise Unsupported("A confirmed failure with GitHub code evidence is required.")
    match = re.match(
        r"GitHub · (?:Commit|Comparison) · https://github\.com/"
        + re.escape(repo)
        + r"/(?:commit/|compare/[0-9a-f]{40}\.\.\.)([0-9a-f]{40}) · ",
        rows["github_code"]["detail"],
    )
    if not match:
        raise Unsupported("The build does not match the configured repository.")
    trace = doc["scenario"][5:]
    for reason in RECIPES:
        keys = ("trace", "span_" + reason, "log_" + reason, "github_code")
        if not all(k in rows for k in keys):
            continue
        ids = [rows[k]["id"] for k in keys]
        if set(ids[:3]) != set(review["evidence_ids"]):
            break
        if all(
            rows[k]["source"] == source and rows[k]["id"] == f"{tenant}:{source}:{trace}:{k[:30]}"
            for k, source in zip(keys, ("obs", "obs", "deploy", "deploy"), strict=True)
        ):
            return match[1], reason, ids
    raise Unsupported("Only cited duplicate-charge and invalid-quote failures are supported.")


def approved_source(revision):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise Unsupported("Invalid revision.")
    result = subprocess.run(
        ["git", "--no-replace-objects", "show", revision + ":" + APP],
        cwd=ROOT,
        env=os.environ.copy(),
        capture_output=True,
        timeout=8,
    )
    if result.returncode or hashlib.sha256(result.stdout).hexdigest() not in APP_DIGESTS:
        raise Unsupported(
            "The build revision is unavailable or its checkout source is not approved."
        )
    return result.stdout.decode()


def run_sandbox(image, source, test):
    name = "clientops-qa-" + uuid4().hex
    runner = Path(__file__).with_name("sandbox_runner.py").read_text(encoding="utf8")
    cmd = [
        DOCKER,
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "--network=none",
        "--read-only",
        "--ulimit=nofile=256:256",
        "--ulimit=core=0:0",
        "--ipc=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=10001:10001",
        "--cpus=1",
        "--memory=384m",
        "--memory-swap=384m",
        "--pids-limit=48",
        "--ulimit",
        "cpu=15:18",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=32m",
        "--workdir=/tmp",
        "-i",
        "--entrypoint=python",
        image,
        "-I",
        "-B",
        "-c",
        runner,
    ]
    try:
        process = subprocess.run(
            cmd,
            input=json.dumps({"source": source, "test": test}).encode(),
            capture_output=True,
            timeout=30,
            check=True,
        )
        return json.loads(process.stdout)
    except subprocess.TimeoutExpired:
        subprocess.run([DOCKER, "rm", "-f", name], capture_output=True, timeout=8)
        raise


def reproduce(source, reason, image, tenant="north"):
    recipe = RECIPES[reason]
    test = {"fault": recipe.fault, "expected": ["ok", 1, recipe.attempts]}
    if tenant != "north":
        test["tenant"] = tenant
    before = run_sandbox(image, source, test)
    if (
        before.get("regression") != "failed"
        or before["observed"] != [reason, recipe.charges, recipe.attempts]
        or not healthy(before)
    ):
        raise Unsupported("The exact failure could not be isolated with healthy controls.")
    return test, before


def propose_patch(source, recipe):
    if source.count(recipe.old) != 1:
        raise Unsupported("Patch context changed.")
    candidate = source.replace(recipe.old, recipe.new)
    diff = "".join(
        difflib.unified_diff(
            source.splitlines(True),
            candidate.splitlines(True),
            fromfile="a/" + APP,
            tofile="b/" + APP,
        )
    )
    return candidate, diff


def healthy(result):
    return (
        result["dependencies"] is True
        and bool(result["controls"])
        and all(result["controls"].values())
    )


def verify(source, candidate, recipe, test, image):
    # Restrict edits to the approved function and exact transformation.
    if (
        digest(source) not in APP_DIGESTS
        or candidate != source.replace(recipe.old, recipe.new)
        or candidate == source
    ):
        raise Unsupported("Unexpected patch content.")

    def outside(code):
        tree = ast.parse(code)
        tree.body = [
            n for n in tree.body if not isinstance(n, ast.FunctionDef) or n.name != recipe.function
        ]
        return ast.dump(tree)

    if outside(source) != outside(candidate):
        raise Unsupported("Unexpected change outside approved function.")
    compile(candidate, APP, "exec")
    after = run_sandbox(image, candidate, test)
    if (
        after.get("regression") != "passed"
        or not healthy(after)
        or after["observed"] != test["expected"]
    ):
        raise Unsupported("The candidate failed regression or QA checks.")
    return after


def engineer(doc, tenant="north", settings=None):
    repo = settings["repository"] if settings else setting(github_key(tenant, "REPO"))
    revision, reason, ids = scope(doc, repo, tenant)
    source = approved_source(revision)
    if tenant != "north" and digest(source) not in WORKSPACE_DIGESTS:
        raise Unsupported("This checkout revision predates workspace support.")

    image = subprocess.check_output(
        [DOCKER, "image", "inspect", "clientops-commerce:local", "--format", "{{.Id}}"],
        stderr=subprocess.PIPE,
        timeout=8,
        text=True,
    ).strip()
    if not re.fullmatch("sha256:[a-f0-9]{64}", image):
        raise RuntimeError("Invalid sandbox image")
    test, before = reproduce(source, reason, image, tenant)
    recipe = RECIPES[reason]
    candidate, diff = propose_patch(source, recipe)
    after = verify(source, candidate, recipe, test, image)
    qa = checkout_report(digest(diff), source, candidate, before, after)
    if not eligible(qa, digest(diff)):
        raise Unsupported("Advanced QA blocked the checkout candidate.")
    return {
        "qa": qa,
        "status": "awaiting_human_review",
        "repository": repo,
        "base_revision": revision,
        "evidence_ids": ids,
        "explanation": recipe.explanation,
        "diff": diff,
        "digest": digest(diff),
        "test": test,
        "before": before,
        "after": after,
        "image": image,
        "function": recipe.function,
        "sensitive_change": recipe.function == "payment",
        "static_checks": ["syntax", "approved edit", "unchanged surrounding code"],
    }
