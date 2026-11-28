"""Which CI jobs a pull request needs, from the files it changes.

    python -m tools.select_jobs --files README.md tests/unit/test_allocation.py

Rules are checked in order and the first match decides for a file; the jobs of all files are
combined. Anything not listed, an empty diff, or a run that is not a pull request selects
everything, so the shortcut can only skip work for changes it understands.

This is deliberately coarse (two jobs, not test-by-test). The variant matrix already keeps the
UI job small; the main saving is not starting a browser for docs or pure-logic changes.
"""
from __future__ import annotations

import argparse
import os
import sys
from fnmatch import fnmatch

FAST, UI = "fast", "ui"
EVERYTHING = frozenset({FAST, UI})

# (patterns, jobs, why) - first match wins
RULES: list[tuple[tuple[str, ...], frozenset[str], str]] = [
    (("tests/unit/*", "tests/api/*", "tests/contract/*", "tests/triage/*", "triage/*",
      "tools/attribute_failures.py", "tools/select_jobs.py", "tools/srm.py"), frozenset({FAST}), "no browser involved"),
    (("app/*", "tests/ui/*", "tests/framework/*", "tools/*", "conftest.py", "pytest.ini",
      "requirements*.txt", ".github/*", "Dockerfile"), EVERYTHING, "can change what the page or the browser tests do"),
    # last, so a Markdown file that is code (triage/prompt.md) is matched by its folder first
    (("*.md", "docs/*", "LICENSE", ".gitignore"), frozenset(), "docs only"),
]


def classify(path: str) -> tuple[frozenset[str], str]:
    for patterns, jobs, why in RULES:
        if any(fnmatch(path, p) for p in patterns):
            return jobs, why
    return EVERYTHING, "not in the rules, so everything runs"


def select(files: list[str], event: str = "pull_request") -> tuple[frozenset[str], list[tuple[str, str, str]]]:
    if event != "pull_request":
        return EVERYTHING, [("*", "everything", f"{event} always runs everything")]
    if not files:
        return EVERYTHING, [("*", "everything", "empty or unknown diff")]
    jobs: set[str] = set()
    table = []
    for f in files:
        file_jobs, why = classify(f)
        jobs |= file_jobs
        table.append((f, ", ".join(sorted(file_jobs)) or "none", why))
    return frozenset(jobs), table


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--files", nargs="*", default=[])
    parser.add_argument("--event", default=os.environ.get("GITHUB_EVENT_NAME", "pull_request"))
    args = parser.parse_args(argv)
    jobs, table = select(args.files, args.event)
    lines = ["## Job selection", "", "| File | Jobs | Why |", "|---|---|---|",
             *[f"| `{f}` | {j} | {w} |" for f, j, w in table], "",
             f"Selected: **{', '.join(sorted(jobs)) or 'none'}**"]
    print("\n".join(lines))
    if out := os.environ.get("GITHUB_OUTPUT"):
        with open(out, "a") as fh:
            fh.write(f"run_fast={'true' if FAST in jobs else 'false'}\nrun_ui={'true' if UI in jobs else 'false'}\n")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as fh:
            fh.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
