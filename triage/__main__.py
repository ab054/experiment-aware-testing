"""AI triage of failed tests, for a pull request.

    python -m triage --junit artifacts/fast-junit.xml artifacts/ui-junit.xml \\
                     --results artifacts/fast.json artifacts/ui.json --artifacts artifacts/ui --base <sha>

1 bundle     plain Python: failures, their variants, page HTML, the attribution report
2 prefilter  plain Python: known environment problems get a label without a model call
3 diagnose   one model call per failure (capped), versioned prompt, JSON answer checked against a schema
4 verify     plain Python: patch rules, applied in a scratch copy, the failed test re-run there
5 report     one pull request comment

Writes triage-results.json and triage-report.md. Always exits 0: a broken triage step must not
turn a red build into a different red build. It never pushes, commits or merges.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from triage import diagnose as dg
from triage import prefilter, report, verify
from triage.bundle import build_bundle


def pr_context(base: str | None, head: str) -> dict:
    diff = ""
    if base:
        out = subprocess.run(["git", "diff", f"{base}...{head}"], capture_output=True, text=True)
        diff = out.stdout if out.returncode == 0 else ""
    return {"title": os.environ.get("PR_TITLE", ""), "body": os.environ.get("PR_BODY", ""), "diff": diff}


def group(failures: list[dict]) -> list[dict]:
    """One representative per test function: the same test failing in 24 variant combinations is
    one problem, so it costs one model call and one entry in the comment."""
    groups: dict[str, dict] = {}
    for f in failures:
        key = f["id"].split("[")[0]
        if key in groups:
            groups[key]["also_failed"].append(f["id"])
        else:
            groups[key] = {**f, "also_failed": []}
    return list(groups.values())


def triage(failures: list[dict], attribution: list[str], pr: dict, repo: Path, client_factory) -> list[dict]:
    results, sent, client = [], 0, None
    for failure in group(failures):
        diagnosis = prefilter.prefilter(failure)
        if diagnosis is None:
            if sent >= dg.MAX_FAILURES:
                diagnosis = _non_answer("More failures than the per-run limit; this one was not sent to the model.", "limit")
            else:
                client = client or client_factory()
                if client is None:
                    diagnosis = _non_answer("No ANTHROPIC_API_KEY is configured for this run, so there is no diagnosis.", "no_key")
                else:
                    sent += 1
                    diagnosis = dg.diagnose(failure, pr, attribution, client)
        status, detail = verify.verify(diagnosis["patch"], diagnosis["fix_target"], failure["id"], repo)
        results.append({"id": failure["id"], "layer": failure["layer"], "variants": failure["variants"],
                        "also_failed": failure["also_failed"],
                        "diagnosis": diagnosis, "verification": {"status": status, "detail": detail}})
    return results


def _non_answer(why: str, source: str) -> dict:
    return {"category": None, "fix_target": "none", "root_cause": why, "evidence": [], "patch": "",
            "confidence": "low", "source": source}


def make_client():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    import anthropic
    return anthropic.Anthropic()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="AI triage of failed tests")
    parser.add_argument("--junit", nargs="+", required=True, type=Path)
    parser.add_argument("--results", nargs="*", default=[], type=Path, help="results JSON files (variants per test)")
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts/ui"), help="UI failure artifacts")
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--out", type=Path, default=Path("."))
    args = parser.parse_args(argv)

    try:
        repo = args.repo.resolve()
        failures, attribution = build_bundle(args.junit, repo, results_files=args.results, artifacts_root=args.artifacts)
        results = triage(failures, attribution, pr_context(args.base, args.head), repo, make_client)
    except Exception as error:  # noqa: BLE001
        print(f"triage failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 0
    (args.out / "triage-results.json").write_text(json.dumps(results, indent=2))
    (args.out / "triage-report.md").write_text(report.render(results, attribution))
    verified = sum(r["verification"]["status"] == verify.VERIFIED for r in results)
    print(f"{len(results)} failures, {verified} fixes verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
