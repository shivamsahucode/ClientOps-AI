"""Collect numeric unittest telemetry exclusively inside the disposable container."""

import dis
import importlib
import json
import os
import statistics
import sys
import time
import types
import unittest
from pathlib import Path

ROOT = Path("/tmp/project")
sys.path.insert(0, str(ROOT))


def executable(code):
    lines = {line for _, line in dis.findlinestarts(code) if line and line > 0}
    for child in code.co_consts:
        if isinstance(child, types.CodeType):
            lines.update(executable(child))
    return lines


def group(test):
    name = test.id().lower()
    if "test_clientops_regression." in name:
        return "regression"
    if "contract" in name:
        return "contract"
    if "integration" in name:
        return "integration"
    return "unit"


class Result(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.counts = {key: [0, 0, 0] for key in ("unit", "integration", "contract", "regression")}

    def startTest(self, test):
        self.counts[group(test)][0] += 1
        super().startTest(test)

    def addSuccess(self, test):
        self.counts[group(test)][1] += 1
        super().addSuccess(test)

    def addSkip(self, test, reason):
        self.counts[group(test)][2] += 1
        super().addSkip(test, reason)


def measure():
    request = json.loads(sys.argv[1])
    target = str(ROOT / request["path"])
    lines = executable(compile(Path(target).read_bytes(), target, "exec"))
    hits = set()

    def trace(frame, event, arg):
        if frame.f_code.co_filename != target:
            return None
        if event == "line":
            hits.add(frame.f_lineno)
        return trace

    result = Result()
    sys.settrace(trace)
    try:
        suite = unittest.defaultTestLoader.discover("tests" if os.path.isdir("tests") else ".")
        suite.run(result)
    finally:
        sys.settrace(None)
    module = importlib.import_module(request["path"][:-3].replace("/", "."))
    fn = getattr(module, request["name"])
    args = request["args"]
    samples = []
    for _ in range(7):
        start = time.perf_counter_ns()
        for _ in range(2000):
            fn(*args)
        samples.append((time.perf_counter_ns() - start) // 2000)
    return dict(
        groups=result.counts,
        covered=len(hits & lines),
        lines=len(lines),
        edited=request["line"] in hits,
        ns=max(1, statistics.median(samples)),
        ok=result.wasSuccessful() and result.testsRun > 0,
    )


if __name__ == "__main__":
    result = measure()
    with open("/tmp/qa-result", "x") as stream:
        json.dump(result, stream)
