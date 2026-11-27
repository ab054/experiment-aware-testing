"""Step 2, plain Python: failures with a known cause get a label without a model call (keeps cost near zero)."""
from __future__ import annotations

import re

# (pattern, why). Matched against the failure message and traceback.
ENVIRONMENT_PATTERNS = [
    (r"Executable doesn't exist|playwright install", "the browser for Playwright is not installed"),
    (r"app did not start on", "the app under test could not start"),
    (r"OverrideNotApplied|page did not serve the forced variants", "the page did not serve the forced variants (flag environment, not product)"),
    (r"Connection refused|ConnectError", "a service the test needs was not reachable"),
]


def prefilter(failure: dict) -> dict | None:
    """A ready diagnosis, or None when the failure needs the model."""
    text = failure["message"] + "\n" + failure["traceback"]
    for pattern, why in ENVIRONMENT_PATTERNS:
        if re.search(pattern, text):
            return {"category": "environment", "fix_target": "none", "root_cause": f"The test could not run properly: {why}.",
                    "evidence": [], "patch": "", "confidence": "high", "source": "prefilter"}
    return None
