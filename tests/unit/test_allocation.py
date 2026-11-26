"""User allocation: who sees which variant. Pure functions, no I/O."""
from collections import Counter

import pytest

from app.experiments import (CONTROL, Experiment, OverrideError, Variant, allocate, assign, capabilities, load,
                             parse, parse_overrides)

pytestmark = pytest.mark.unit

CONFIG = load()
USERS = [f"user-{i}" for i in range(20_000)]


def exp(key="e", enabled=True, **weights):
    variants = tuple(Variant(n, w, frozenset(), frozenset()) for n, w in weights.items())
    return Experiment(key, "zone", enabled, variants)


def test_the_same_user_always_gets_the_same_variant():
    e = CONFIG.experiments["cta_position"]
    assert {allocate(e, "user-42", CONFIG.salt) for _ in range(100)} == {allocate(e, "user-42", CONFIG.salt)}


@pytest.mark.parametrize("key", list(CONFIG.experiments))
def test_traffic_split_follows_the_weights(key):
    e = CONFIG.experiments[key]
    counts = Counter(allocate(e, u, CONFIG.salt) for u in USERS)
    for v in e.variants:
        share = 100 * counts[v.name] / len(USERS)
        assert share == pytest.approx(v.weight, abs=1.5), f"{key}={v.name}: {share:.1f}% instead of {v.weight}%"


def test_experiments_bucket_independently():
    # Being in one variant of an experiment must not predict the variant of another.
    cta, price = CONFIG.experiments["cta_position"], CONFIG.experiments["price_display"]
    sticky_users = [u for u in USERS if allocate(cta, u, CONFIG.salt) == "sticky"]
    share = sum(allocate(price, u, CONFIG.salt) == "installments" for u in sticky_users) / len(sticky_users)
    assert share == pytest.approx(0.25, abs=0.03)


def test_a_disabled_experiment_serves_control_to_everyone():
    e = exp(enabled=False, control=10, b=90)
    assert {allocate(e, u, "s") for u in USERS[:500]} == {CONTROL}


def test_a_new_salt_reshuffles_users():
    e = exp(control=50, b=50)
    moved = sum(allocate(e, u, "s1") != allocate(e, u, "s2") for u in USERS[:2000])
    assert 800 < moved < 1200  # about half change, as two independent 50/50 draws would


def test_overrides_win_over_allocation():
    forced = assign("any-user", CONFIG, {"cta_position": "sticky"})
    assert forced["cta_position"] == "sticky"
    assert set(forced) == set(CONFIG.experiments)


@pytest.mark.parametrize("text", ["cta_position:nope", "no_such_experiment:control", "cta_position"])
def test_a_bad_override_is_an_error_not_a_silent_default(text):
    with pytest.raises(OverrideError):
        parse_overrides(text, CONFIG)


def test_capabilities_add_and_remove_by_variant():
    base = {k: CONTROL for k in CONFIG.experiments}
    assert "installments" in capabilities(base | {"price_display": "installments"}, CONFIG)
    assert "recommendations" not in capabilities(base | {"recommendations": "off"}, CONFIG)
    assert CONFIG.required <= capabilities(base, CONFIG)


def test_unquoted_yaml_booleans_are_rejected():
    # `off:` unquoted is the YAML boolean false; it once turned a variant into `False`.
    with pytest.raises(ValueError, match="quote it"):
        parse({"salt": "s", "required": [], "experiments": {"e": {"zone": "z", "variants": {False: {"weight": 100}}}}})
