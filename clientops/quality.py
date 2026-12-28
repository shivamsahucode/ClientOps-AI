"""Versioned QA gates. Retain structured counts only, never repository test output."""

import ast
import base64
import json
import re

GROUPS = ("unit", "integration", "contract", "regression")
LABELS = (
    "Unit tests",
    "Integration tests",
    "API contracts",
    "Regression",
    "Static analysis",
    "Dependencies",
    "Line coverage",
    "Performance",
    "Secret scan",
    "Environment",
)

SECRET = re.compile(
    r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----|gh[pousr]_[a-zA-Z0-9]{20,}|github_pat_[\w]{20,}|"
    r"AKIA[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{20,}|://[^\s/:]+:[^\s/@]+@|"
    r"""(?i:\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|token)\s*[:=]\s*["'][^"'\n]{8,}["'])"""
)


def secrets(files):
    return sum(
        bool(SECRET.search(base64.b64decode(data).decode("utf8", "replace")))
        for path, data in files.items()
        if path.endswith((".py", ".txt"))
    )


def static_issues(source):
    tree = ast.parse(source)
    issues = 0
    for n in ast.walk(tree):
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id in {"eval", "exec", "compile", "__import__"}
        ):
            issues += 1
        if isinstance(n, ast.Assert) and isinstance(n.test, ast.Tuple):
            issues += 1
        if (
            isinstance(n, ast.BinOp)
            and isinstance(n.op, (ast.Div, ast.FloorDiv, ast.Mod))
            and isinstance(n.right, ast.Constant)
            and n.right.value == 0
        ):
            issues += 1
    return issues


def measurements(raw):
    """Reject unknown fields, malformed output, negative or contradictory counts."""
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or set(data) != {
            "groups",
            "covered",
            "lines",
            "edited",
            "ns",
            "ok",
        }:
            return None

        def count(n):
            return type(n) is int and 0 <= n <= 1_000_000

        if not (
            count(data["covered"])
            and count(data["lines"])
            and 0 < data["lines"]
            and data["covered"] <= data["lines"]
            and type(data["ns"]) is int
            and 0 < data["ns"] <= 10**10
            and type(data["edited"]) is bool
            and type(data["ok"]) is bool
            and isinstance(data["groups"], dict)
            and set(data["groups"]) == set(GROUPS)
        ):
            return None
        for counts in data["groups"].values():
            if (
                not isinstance(counts, list)
                or len(counts) != 3
                or not all(map(count, counts))
                or sum(counts[1:]) > counts[0]
            ):
                return None
        return data
    except (ValueError, TypeError, RecursionError):
        return None


def check(label, before, after, passed):
    return dict(
        label=label,
        before=str(before),
        after=str(after),
        status="missing" if passed is None else "passed" if passed else "failed",
    )


def report(rows, digest):
    return dict(version=25, digest=digest, checks=rows)


def eligible(qa, digest):
    if not isinstance(qa, dict) or qa.get("version") != 25 or qa.get("digest") != digest:
        return False
    checks = qa.get("checks")
    return (
        isinstance(checks, list)
        and len(checks) == len(LABELS)
        and all(
            isinstance(row, dict)
            and row.get("label") == label
            and (
                row.get("status") == "passed"
                or (row.get("status") == "missing" and label in LABELS[:3])
            )
            for label, row in zip(LABELS, checks)
        )
        and any(row["status"] == "passed" for row in checks[:3])
    )


def perf(before, after, floor=5000):
    def label(value):
        return f"{value:,} ns" if value else "Unavailable"

    return check(
        "Performance",
        label(before),
        label(after),
        bool(before and after and after <= max(floor, before * 3)),
    )


def compare(digest, original, patched, test, baseline, suite, regression, full):
    old = suite.get("metrics")
    new = full.get("metrics")
    rows = []
    for group, label in zip(GROUPS[:3], LABELS):
        a = old["groups"][group] if old else None
        b = new["groups"][group] if new else None

        def summary(values):
            if values is None:
                return "Unavailable"
            total, passed, skipped = values
            return f"{passed}/{total} passed · {skipped} skipped" if total else "Not supplied"

        ok = bool(a and b and a[0] == b[0] and b[0] == b[1])
        if a and b and a[0] == b[0] == 0:
            ok = None
        rows.append(check(label, summary(a), summary(b), ok))
    rows.append(
        check(
            "Regression",
            baseline["status"],
            regression["status"],
            baseline["status"] == "tests_failed"
            and regression["status"] == "passed"
            and new
            and new["groups"]["regression"] == [1, 1, 0]
            or False,
        )
    )
    prior = static_issues(original)
    issues = static_issues(patched) + static_issues(test)
    rows.append(check("Static analysis", f"{prior} findings", f"{issues} findings", issues == 0))
    rows.append(
        check(
            "Dependencies",
            "pip check passed" if old else "Unverified",
            "pip check passed" if new else "Unverified",
            bool(old and new),
        )
    )

    def coverage(m):
        return (
            f"{m['covered']}/{m['lines']} · {m['covered'] / m['lines']:.1%}" if m else "Unavailable"
        )

    rows.append(
        check(
            "Line coverage",
            coverage(old),
            coverage(new),
            bool(
                old
                and new
                and new["edited"]
                and new["covered"] * old["lines"] >= old["covered"] * new["lines"]
            ),
        )
    )
    rows.append(perf(old and old["ns"], new and new["ns"]))
    clean = not SECRET.search(patched + test)
    rows.append(check("Secret scan", "Input scan clear", "Clear" if clean else "Flagged", clean))
    same = len({r["image"] for r in (baseline, suite, regression, full)}) == 1
    rows.append(
        check(
            "Environment",
            suite["status"],
            full["status"],
            bool(same and full["status"] == "passed" and new and new["ok"]),
        )
    )
    return report(rows, digest)


def checkout_report(digest, source, candidate, before, after):
    def coverage(row):
        return f"{row['covered']}/{row['lines']} lines"

    def flag(value):
        return "Passed" if value else "Failed"

    old = before["controls"]
    new = after["controls"]
    prior = static_issues(source)
    issues = static_issues(candidate)
    clean = not SECRET.search(candidate)
    return report(
        [
            check(
                "Unit tests",
                flag(before["unit"]),
                flag(after["unit"]),
                before["unit"] and after["unit"],
            ),
            check(
                "Integration tests",
                flag(all(old.values())),
                flag(all(new.values())),
                all(old.values()) and all(new.values()),
            ),
            check(
                "API contracts",
                flag(old["current"] and old["legacy"]),
                flag(new["current"] and new["legacy"]),
                new["current"] and new["legacy"],
            ),
            check(
                "Regression",
                before["regression"],
                after["regression"],
                before["regression"] == "failed" and after["regression"] == "passed",
            ),
            check("Static analysis", f"{prior} findings", f"{issues} findings", issues == 0),
            check(
                "Dependencies",
                flag(before["dependencies"]),
                flag(after["dependencies"]),
                before["dependencies"] and after["dependencies"],
            ),
            check(
                "Line coverage",
                coverage(before),
                coverage(after),
                0 < after["covered"] <= after["lines"],
            ),
            perf(before["ns"], after["ns"], 5_000_000),
            check(
                "Secret scan",
                "Clear" if not SECRET.search(source) else "Flagged",
                "Clear" if clean else "Flagged",
                clean,
            ),
            check("Environment", "Checkout image", "Same image", True),
        ],
        digest,
    )
