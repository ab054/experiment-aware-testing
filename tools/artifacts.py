"""Where a failed test's evidence is saved. Shared by the UI fixtures (writers) and the triage bot (reader)."""
import re
from pathlib import Path

UI_ARTIFACTS = Path("artifacts/ui")


def folder_for(nodeid: str, root: Path = UI_ARTIFACTS) -> Path:
    return root / re.sub(r"[^\w.=,-]+", "_", nodeid)[-150:]
