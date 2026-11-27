"""Step 1, plain Python: one evidence bundle per failed test. No model involved.

From the JUnit report: the test id, message and traceback, and the test's source.
From the results JSON: the variants the test ran in.
From the UI artifacts: variants.json and the page HTML at the moment of failure.
From the attribution report: which variant the failures as a whole point at.
"""
from __future__ import annotations

import ast
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from tools.artifacts import folder_for
from tools.attribute_failures import attribute

MAX_TRACE = 3000
MAX_SOURCE = 3000
MAX_PAGE = 4000


def _clip(text: str, limit: int, keep_end: bool = False) -> str:
    if len(text) <= limit:
        return text
    return ("...[cut]\n" + text[-limit:]) if keep_end else (text[:limit] + "\n...[cut]")


def locate(classname: str, root: Path) -> tuple[str, str | None]:
    """'tests.ui.test_x.TestY' -> ('tests/ui/test_x.py', 'TestY'): the longest prefix that is a file."""
    parts = classname.split(".")
    for end in range(len(parts), 0, -1):
        candidate = "/".join(parts[:end]) + ".py"
        if (root / candidate).is_file():
            return candidate, ".".join(parts[end:]) or None
    return "/".join(parts) + ".py", None


def function_source(path: Path, name: str) -> str:
    base = name.split("[")[0]
    try:
        text = path.read_text()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == base:
                lines = text.splitlines()
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                return "\n".join(lines[start - 1:node.end_lineno])
    except (OSError, SyntaxError):
        pass
    return ""


def layer_of(path: str) -> str:
    parts = path.split("/")
    return parts[1] if len(parts) > 2 and parts[0] == "tests" else "unknown"


def parse_junit(path: Path, root: Path) -> list[dict]:
    failures = []
    for case in ET.parse(path).getroot().iter("testcase"):
        problem = case.find("failure")
        if problem is None:
            problem = case.find("error")
        if problem is None:
            continue
        file, owner = locate(case.get("classname", ""), root)
        name = case.get("name", "")
        nodeid = "::".join(p for p in (file, owner and owner.replace(".", "::"), name) if p)
        failures.append({
            "id": nodeid,
            "layer": layer_of(file),
            "file": file,
            "name": name,
            "message": _clip(problem.get("message") or "", 800),
            "traceback": _clip((problem.text or "").strip(), MAX_TRACE, keep_end=True),
            "test_source": _clip(function_source(root / file, name), MAX_SOURCE),
            "variants": None,
            "evidence_files": {},
        })
    return failures


def build_bundle(junit_files: list[Path], root: Path, *, results_files: list[Path] = (),
                 artifacts_root: Path | None = None) -> tuple[list[dict], list[str]]:
    """Returns (failures, attribution notes). Missing files are skipped."""
    failures: list[dict] = []
    for path in junit_files:
        if Path(path).is_file():
            failures += parse_junit(Path(path), root)

    records = [r for p in results_files if Path(p).is_file() for r in json.loads(Path(p).read_text())]
    variants = {r["nodeid"]: r.get("experiments") for r in records}
    for f in failures:
        f["variants"] = variants.get(f["id"])
        if artifacts_root is not None:
            folder = folder_for(f["id"], artifacts_root)
            for filename, limit in (("variants.json", 1000), ("page.html", MAX_PAGE)):
                if (folder / filename).is_file():
                    f["evidence_files"][filename] = _clip((folder / filename).read_text(errors="replace"), limit)

    _, notes = attribute(records) if records else ([], [])
    return failures, notes
