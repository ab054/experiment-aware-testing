"""No variant ships without a test of what it is for.

Every non-control variant in experiments.yaml needs at least one test marked
`@pytest.mark.experiment(key, variant)` in tests/ui/test_experiment_features.py. A pull request
that adds a variant without one fails here, before it reaches users. (Control is covered by the
core flows and the out-of-bucket tests.)
"""
import pytest

from app.experiments import CONTROL, load
from tests.ui import test_experiment_features as features

pytestmark = pytest.mark.contract

CONFIG = load()


def variants_with_a_feature_test() -> set[tuple[str, str]]:
    out = set()
    for name in dir(features):
        func = getattr(features, name)
        for mark in getattr(func, "pytestmark", []):
            if name.startswith("test_") and mark.name == "experiment":
                out.add(tuple(mark.args))
    return out


@pytest.mark.parametrize("key, variant", [(k, v.name) for k, e in CONFIG.experiments.items()
                                          for v in e.variants if v.name != CONTROL],
                         ids=lambda x: x)
def test_every_variant_has_a_test_of_what_it_is_for(key, variant):
    assert (key, variant) in variants_with_a_feature_test(), (
        f"{key}={variant} has no @pytest.mark.experiment({key!r}, {variant!r}) test in "
        "tests/ui/test_experiment_features.py")


def test_experiment_tests_only_name_variants_that_exist():
    known = {(k, v.name) for k, e in CONFIG.experiments.items() for v in e.variants}
    assert variants_with_a_feature_test() <= known, sorted(variants_with_a_feature_test() - known)
