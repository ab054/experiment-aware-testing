"""Step 5: one pull request comment: attribution first, then a table, then cause, evidence and patch per failure."""
from __future__ import annotations

MARKER = "<!-- experiment-triage -->"
SOURCE_NOTE = {"prefilter": "known pattern, no model call", "model": "model diagnosis", "error": "no usable model answer",
               "limit": "over the per-run limit", "no_key": "no API key configured"}


def _cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _variants(v: dict | None) -> str:
    if not v:
        return ""
    changed = [f"{k}={val}" for k, val in sorted(v.items()) if val != "control"]
    return ", ".join(changed) or "all control"


def render(results: list[dict], attribution: list[str]) -> str:
    if not results:
        return ""
    total = sum(1 + len(r.get("also_failed", [])) for r in results)
    lines = [MARKER, "## Test failure triage", "",
             f"{total} failed test run(s) in {len(results)} test function(s). The bot only suggests: "
             "nothing is pushed or merged, a person decides.", ""]
    if attribution:
        lines += ["**Attribution by experiment:**", *[f"- {n}" for n in attribution], ""]
    lines += ["| Test | Variants | Category | Fix in | Confidence | Fix check |", "|---|---|---|---|---|---|"]
    for r in results:
        d = r["diagnosis"]
        more = f" (+{len(r['also_failed'])} more variant combinations)" if r.get("also_failed") else ""
        lines.append(f"| `{_cell(r['id'])}`{more} | {_cell(_variants(r.get('variants')))} | {d['category'] or 'not analysed'} "
                     f"| {d['fix_target']} | {d['confidence']} | {r['verification']['status']} |")
    for r in results:
        d = r["diagnosis"]
        lines += ["", "---", f"### `{r['id']}`", "",
                  f"**{d['category'] or 'no diagnosis'}** ({SOURCE_NOTE.get(d['source'], d['source'])}). {d['root_cause']}", ""]
        if d["evidence"]:
            # a code block, not a quote: quoted lines such as "# comment" would render as headings
            quoted = [e.replace("```", "'''").replace("\n", " ") for e in d["evidence"]]
            lines += ["Evidence:", "", "```text", *quoted, "```", ""]
        if d["category"] == "intended_change":
            lines += ["The pull request changed this behaviour on purpose. Update the test's expectation, "
                      "and confirm the change with the experiment owner.", ""]
        status = r["verification"]
        lines.append(f"Fix check: **{status['status']}**" + (f" ({_cell(status['detail'])})" if status["detail"] else ""))
        if d["patch"]:
            lines += ["", "<details><summary>Suggested patch</summary>", "", "```diff", d["patch"].rstrip(), "```", "", "</details>"]
    return "\n".join(lines) + "\n"
