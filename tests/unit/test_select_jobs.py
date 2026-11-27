"""Job selection: skips only what it understands, runs everything otherwise."""
import pytest

from tools.select_jobs import EVERYTHING, FAST, UI, select

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("files, jobs", [
    pytest.param(["README.md"], set(), id="docs-only-runs-nothing"),
    pytest.param(["tests/unit/test_allocation.py"], {FAST}, id="pure-logic-skips-the-browser"),
    pytest.param(["triage/prompt.md"], {FAST}, id="triage-prompt-is-not-docs"),
    pytest.param(["app/templates/pdp.html"], EVERYTHING, id="page-change-runs-everything"),
    pytest.param(["app/experiments.yaml"], EVERYTHING, id="experiment-config-runs-everything"),
    pytest.param(["tools/variant_matrix.py"], EVERYTHING, id="matrix-change-runs-everything"),
    pytest.param(["README.md", "tests/api/test_api.py"], {FAST}, id="jobs-of-all-files-combine"),
    pytest.param(["something/new.txt"], EVERYTHING, id="unknown-file-runs-everything"),
    pytest.param([], EVERYTHING, id="empty-diff-runs-everything"),
])
def test_pull_request_selection(files, jobs):
    assert select(files)[0] == jobs


@pytest.mark.parametrize("event", ["push", "schedule", "workflow_dispatch"])
def test_anything_but_a_pull_request_runs_everything(event):
    assert select(["README.md"], event)[0] == EVERYTHING
