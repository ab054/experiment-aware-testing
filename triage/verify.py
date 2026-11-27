"""Step 4, plain Python: try the suggested patch in a scratch copy and re-run only the failed test.

The model's patch is never trusted: it is checked against rules first, applied to a throw-away
copy, and counted as a fix only if the previously failing test passes there. UI tests are re-run
too: the CI job that runs the bot has a browser.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FORBIDDEN_PREFIXES = (".github/", "triage/", "tools/", "requirements", ".git/")
APP_PREFIXES = ("app/",)
TEST_PREFIXES = ("tests/",)
IGNORE = shutil.ignore_patterns(".git", ".venv", "venv", "__pycache__", ".pytest_cache", "artifacts")

VERIFIED, DID_NOT_HELP, NOT_ATTEMPTED, REJECTED = "fix verified", "fix did not help", "not attempted", "patch rejected"


def patch_files(patch: str) -> set[str]:
    return {m.group(1) for m in re.finditer(r"^(?:\+\+\+ b|--- a)/(\S+)", patch, re.M)}


def check_patch(patch: str, fix_target: str) -> str | None:
    """A reason to reject the patch, or None when it is acceptable."""
    files = patch_files(patch)
    if not files:
        return "the patch changes no file"
    if re.search(r"^\+\+\+ /dev/null", patch, re.M):
        return "the patch deletes a file"
    for path in files:
        if path.startswith("/") or ".." in path.split("/"):
            return f"unsafe path {path}"
        if path.startswith(FORBIDDEN_PREFIXES):
            return f"{path} is off limits for the bot"
        if fix_target == "app" and not path.startswith(APP_PREFIXES):
            return f"an app fix must only edit app/ ({path})"
        if fix_target == "test" and not path.startswith(TEST_PREFIXES):
            return f"a test fix must only edit tests/ ({path})"
    return None


def _apply(patch: str, repo: Path, *flags: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "apply", "--whitespace=nowarn", *flags, "-"], input=patch, text=True,
                          cwd=repo, capture_output=True)


def verify(patch: str, fix_target: str, test_id: str, repo: Path, *, timeout: int = 300) -> tuple[str, str]:
    """Returns (status, detail)."""
    if not patch:
        return NOT_ATTEMPTED, "no patch"
    reason = check_patch(patch, fix_target)
    if reason:
        return REJECTED, reason
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "repo"
        shutil.copytree(repo, scratch, ignore=IGNORE)
        applied = _apply(patch, scratch)
        if applied.returncode:
            # Models often miscount the lines in a hunk header (@@ -46,10 +46,11 @@ for a 9-line
            # hunk). The hunk body is what matters, so try again with the counts recomputed from it.
            recounted = _apply(patch, scratch, "--recount")
            if recounted.returncode:
                return REJECTED, "the patch does not apply: " + applied.stderr.strip()[:300]
        try:
            run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", test_id],
                                 cwd=scratch, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return DID_NOT_HELP, "the re-run timed out"
        last = (run.stdout.strip().splitlines() or [""])[-1].strip()
        return (VERIFIED if run.returncode == 0 else DID_NOT_HELP), last
