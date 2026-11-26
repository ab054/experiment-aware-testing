"""Root pytest config: layer markers, the matrix tier option, the results recorder."""
from pathlib import Path

import pytest

from tests.framework.results import ResultsRecorder
from tools.variant_matrix import TIERS

LAYERS = ("unit", "contract", "api", "ui")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--matrix", default="pr", choices=TIERS,
                     help="which variant combinations the UI tests run on (see tools/variant_matrix.py)")
    parser.addoption("--matrix-seed", type=int, default=None, help="seed for the nightly random sample")
    parser.addoption("--results-json", default=None, help="write one JSON record per test (outcome + variants)")


def pytest_configure(config: pytest.Config) -> None:
    path = config.getoption("--results-json")
    if path:
        config.pluginmanager.register(ResultsRecorder(Path(path)), "results-recorder")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    # Every test declares its layer, so CI can run layers separately and nothing hides unlabelled.
    for item in items:
        if not any(item.get_closest_marker(layer) for layer in LAYERS):
            raise pytest.UsageError(f"{item.nodeid} has no layer marker; use one of {LAYERS}")
