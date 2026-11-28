"""The variant matrix: small, but with the coverage each tier promises."""
import itertools

import pytest

from app.experiments import CONTROL, load
from tools.variant_matrix import all_combinations, combo_id, for_test, pairwise, tier, zones

pytestmark = pytest.mark.unit

CONFIG = load()


def test_tiers_grow_and_stay_far_below_every_combination():
    sizes = [len(tier(t, CONFIG, seed=1)) for t in ("smoke", "pr", "main", "nightly")]
    assert sizes == sorted(sizes)
    assert sizes[-1] < len(all_combinations(CONFIG)) / 2


def test_pr_tier_runs_every_variant_at_least_once():
    seen = {(k, v) for c in tier("pr", CONFIG) for k, v in c.items()}
    assert seen == {(k, v.name) for k, e in CONFIG.experiments.items() for v in e.variants}


def test_main_tier_covers_every_pair_within_a_zone():
    combos = tier("main", CONFIG)
    for keys in zones(CONFIG).values():
        for a, b in itertools.combinations(keys, 2):
            for va in CONFIG.experiments[a].variants:
                for vb in CONFIG.experiments[b].variants:
                    assert any(c[a] == va.name and c[b] == vb.name for c in combos), (a, va.name, b, vb.name)


def test_pairwise_keeps_other_experiments_at_control():
    for combo in pairwise(CONFIG, ["cta_position", "price_display"]):
        assert combo["recommendations"] == CONTROL and combo["size_selector"] == CONTROL


def test_nightly_sample_is_reproducible_from_its_seed():
    assert tier("nightly", CONFIG, seed=7) == tier("nightly", CONFIG, seed=7)


def test_ids_name_only_what_differs_from_control():
    assert combo_id({k: CONTROL for k in CONFIG.experiments}) == "all-control"
    assert combo_id({k: CONTROL for k in CONFIG.experiments} | {"cta_position": "top"}) == "cta_position=top"


# --- which combinations a single test runs on -----------------------------------------------

def test_a_core_flow_test_runs_on_the_whole_tier():
    combos = tier("main", CONFIG)
    assert for_test(combos, CONFIG) == combos


def test_an_experiment_test_runs_only_where_its_variant_is_on():
    combos = tier("main", CONFIG)
    picked = for_test(combos, CONFIG, experiment=("cta_position", "sticky"))
    assert picked and all(c["cta_position"] == "sticky" for c in picked)
    assert len(picked) < len(combos)


def test_an_experiment_test_still_runs_when_the_tier_lacks_its_variant():
    picked = for_test(tier("smoke", CONFIG), CONFIG, experiment=("cta_position", "sticky"))
    assert picked == [{k: CONTROL for k in CONFIG.experiments} | {"cta_position": "sticky"}]


def test_an_out_of_bucket_test_runs_only_on_all_control():
    assert for_test(tier("nightly", CONFIG, seed=1), CONFIG, out_of_bucket=True) == [{k: CONTROL for k in CONFIG.experiments}]


def test_an_experiment_test_naming_an_unknown_variant_is_an_error():
    with pytest.raises(KeyError):
        for_test(tier("pr", CONFIG), CONFIG, experiment=("cta_position", "middle"))
