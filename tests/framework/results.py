"""A small pytest plugin: one JSON record per test with its outcome and the variants it ran in.

    pytest --results-json artifacts/results.json

`tools/attribute_failures.py` reads this file. A test that failed and then passed on a rerun
is recorded as `flaky`, never as a clean pass, so retries measure instability instead of hiding it.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest


class ResultsRecorder:
    def __init__(self, path: Path):
        self.path = path
        self.records: dict[str, dict] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        rec = self.records.setdefault(
            report.nodeid, {"nodeid": report.nodeid, "outcome": "passed", "reruns": 0, "experiments": None})
        for name, value in report.user_properties:
            if name == "experiments":
                rec["experiments"] = json.loads(value)

        if report.outcome == "rerun":  # pytest-rerunfailures: this attempt failed, another follows
            rec["reruns"] += 1
            return
        if report.skipped and report.when == "setup":
            rec["outcome"] = "skipped"
        elif report.failed:
            rec["outcome"] = "failed"
            last_line = (report.longreprtext or "").strip().splitlines()[-1:] or [""]
            rec["error"] = last_line[0][:300]
        elif report.when == "call" and report.passed and rec["reruns"]:
            rec["outcome"] = "flaky"

    def pytest_sessionfinish(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(list(self.records.values()), indent=2))
