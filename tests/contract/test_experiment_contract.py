"""The page contract, for every variant combination, without a browser.

The UI tests run on a selected matrix. This layer is how every one of the 54 combinations is
still checked on every pull request: the page is rendered on the server and searched for each
capability's test id. It takes well under a second and catches the most common experiment bug,
"a variant forgot an element", before any browser starts.
"""
import json
import re

import pytest
from fastapi.testclient import TestClient

from app.contract import ALL_CAPABILITIES, CAPABILITY_SELECTORS
from app.experiments import CONTROL, capabilities, load
from app.main import create_app
from tools.variant_matrix import all_combinations, combo_id, to_override

pytestmark = pytest.mark.contract

CONFIG = load()
COMBOS = all_combinations(CONFIG)
TEST_IDS = {cap: re.search(r'data-testid="([^"]+)"', sel).group(1) for cap, sel in CAPABILITY_SELECTORS.items()}


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())  # read-only requests only, so one client for the module is safe


# --- the config itself ----------------------------------------------------------------------

@pytest.mark.parametrize("key", list(CONFIG.experiments))
def test_weights_add_up_to_100(key):
    assert sum(v.weight for v in CONFIG.experiments[key].variants) == pytest.approx(100)


@pytest.mark.parametrize("key", list(CONFIG.experiments))
def test_every_experiment_has_a_control(key):
    assert CONTROL in [v.name for v in CONFIG.experiments[key].variants]


def test_variants_only_name_capabilities_the_tests_can_find():
    named = {c for e in CONFIG.experiments.values() for v in e.variants for c in v.adds | v.removes}
    assert named <= ALL_CAPABILITIES, f"unknown capabilities: {sorted(named - ALL_CAPABILITIES)}"


def test_no_variant_removes_a_required_capability():
    for key, e in CONFIG.experiments.items():
        for v in e.variants:
            assert not (v.removes & CONFIG.required), f"{key}={v.name} removes {sorted(v.removes & CONFIG.required)}"


# --- every rendered combination -------------------------------------------------------------

@pytest.mark.parametrize("combo", COMBOS, ids=[combo_id(c) for c in COMBOS])
def test_rendered_page_keeps_the_contract(client, combo, record_property):
    record_property("experiments", json.dumps(combo, sort_keys=True))  # for failure attribution
    response = client.get("/product/MC-001", params={"xp": to_override(combo)})
    assert response.status_code == 200
    markup = re.sub(r"<script.*?</script>", "", response.text, flags=re.S)  # scripts mention test ids too

    present = {cap for cap, tid in TEST_IDS.items() if f'data-testid="{tid}"' in markup}
    expected = capabilities(combo, CONFIG)
    assert present == expected, f"missing {sorted(expected - present)}, unexpected {sorted(present - expected)}"
    assert markup.count(f'data-testid="{TEST_IDS["add_to_cart"]}"') == 1, "exactly one Add to cart"
