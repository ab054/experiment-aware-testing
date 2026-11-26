"""Which experiment variant do the failures point at?

    python -m tools.attribute_failures artifacts/results.json [--summary $GITHUB_STEP_SUMMARY]

Every test result carries the variants it ran in (tests/framework/results.py). For each
experiment=variant this counts failures among the runs that had it and among the runs that did
not. A variant whose runs fail while every other run passes is the prime suspect; failures that
also happen in all-control point at the product, not at an experiment.

It is a triage aid, not a verdict: with a small matrix two variants can be confounded, and the
output says so when it happens.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from app.experiments import CONTROL

FAILED = {"failed"}


@dataclass(frozen=True)
class Row:
    experiment: str
    variant: str
    failed_with: int
    runs_with: int
    failed_without: int
    runs_without: int

    @property
    def rate_with(self) -> float:
        return self.failed_with / self.runs_with if self.runs_with else 0.0

    @property
    def rate_without(self) -> float:
        return self.failed_without / self.runs_without if self.runs_without else 0.0


def attribute(records: list[dict]) -> tuple[list[Row], list[str]]:
    runs = [r for r in records if r.get("experiments") and r["outcome"] in {"passed", "failed", "flaky"}]
    failures = [r for r in runs if r["outcome"] in FAILED]
    flaky = [r for r in runs if r["outcome"] == "flaky"]
    notes: list[str] = []
    if flaky:
        notes.append(f"{len(flaky)} test(s) passed only on a retry (flaky): "
                     + ", ".join(sorted(r["nodeid"].split("::")[-1] for r in flaky)[:5]))
    if not failures:
        return [], notes + ["No failures."]

    values = sorted({(k, v) for r in runs for k, v in r["experiments"].items()})
    rows = []
    for key, value in values:
        with_v = [r for r in runs if r["experiments"].get(key) == value]
        without = [r for r in runs if r["experiments"].get(key) != value]
        rows.append(Row(key, value, sum(r["outcome"] in FAILED for r in with_v), len(with_v),
                        sum(r["outcome"] in FAILED for r in without), len(without)))
    rows.sort(key=lambda r: (r.rate_with - r.rate_without, r.failed_with), reverse=True)

    control_failures = [r for r in failures if all(v == CONTROL for v in r["experiments"].values())]
    explains_all = [r for r in rows if r.failed_with == len(failures) and r.failed_without == 0 and r.variant != CONTROL]
    if control_failures:
        notes.append(f"{len(control_failures)} failure(s) also happen with every experiment at control: "
                     "likely a product or environment problem, not an experiment.")
    if len(explains_all) == 1:
        s = explains_all[0]
        notes.append(f"Suspect: {s.experiment}={s.variant}. All {len(failures)} failures ran in it, "
                     f"and none of the {s.runs_without} runs without it failed.")
    elif len(explains_all) > 1:
        names = ", ".join(f"{r.experiment}={r.variant}" for r in explains_all)
        notes.append(f"Several variants explain every failure equally ({names}): they always ran together "
                     "in this matrix. Run each on its own to separate them.")
    else:
        notes.append("No single variant explains every failure; see the table for the strongest signals.")
    return rows, notes


def render(rows: list[Row], notes: list[str], top: int = 8) -> str:
    lines = ["## Failure attribution by experiment", ""]
    lines += [f"- {n}" for n in notes]
    if rows:
        lines += ["", "| Experiment | Variant | Failed with it | Failed without it |", "|---|---|---|---|"]
        for r in rows[:top]:
            lines.append(f"| {r.experiment} | {r.variant} | {r.failed_with}/{r.runs_with} | {r.failed_without}/{r.runs_without} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("--summary", type=Path, help="also append the report here (e.g. $GITHUB_STEP_SUMMARY)")
    args = parser.parse_args(argv)
    if not args.results.exists():
        print(f"no results at {args.results}")
        return 0
    report = render(*attribute(json.loads(args.results.read_text())))
    print(report)
    if args.summary:
        with args.summary.open("a") as f:
            f.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
