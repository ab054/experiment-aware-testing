"""Sample ratio mismatch: the statistics, and the real allocation code checked with them."""
import math

import pytest

from tools.srm import ALARM_P, check, chi2_sf, main, simulate

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("x, df, p", [
    (3.841459, 1, 0.05), (6.634897, 1, 0.01), (10.827566, 1, 0.001),   # textbook critical values
    (7.814728, 3, 0.05), (16.266236, 3, 0.001), (5.991465, 2, 0.05),
    (4.0, 2, math.exp(-2)),                                             # df=2 has a closed form: e^(-x/2)
    (0.5, 3, 0.918891), (40.0, 3, 1.0655e-8),                            # both numerical branches
])
def test_chi_square_tail_matches_known_values(x, df, p):
    assert chi2_sf(x, df) == pytest.approx(p, rel=1e-4)


def test_no_exposures_beyond_zero_means_certainty():
    assert chi2_sf(0, 3) == 1.0


def test_counts_that_match_the_weights_are_fine():
    result = check("size_selector", {"control": 5023, "buttons": 4977})
    assert not result.mismatch and result.p_value > 0.5


def test_a_four_percent_skew_on_ten_thousand_users_is_a_mismatch():
    # 52/48 instead of 50/50: chi-square 16, p about 6e-5
    result = check("size_selector", {"control": 5200, "buttons": 4800})
    assert result.chi2 == pytest.approx(16.0)
    assert result.mismatch and result.p_value < ALARM_P


def test_a_variant_that_gets_nobody_is_a_mismatch():
    # e.g. the sticky variant throws before the exposure is logged
    assert check("cta_position", {"control": 4000, "top": 2000, "bottom": 2000}).mismatch


def test_unknown_variant_names_are_an_error():
    with pytest.raises(ValueError, match="floating"):
        check("cta_position", {"control": 10, "floating": 10})


def test_the_real_allocation_gives_every_experiment_its_configured_shares():
    # End to end through allocate(): 50,000 synthetic users per experiment.
    results = simulate(50_000)
    assert [r.experiment for r in results if r.mismatch] == []


def test_cli_exit_code_signals_a_mismatch(capsys):
    assert main(["size_selector", "control=5200", "buttons=4800"]) == 1
    assert "Sample ratio mismatch in: size_selector" in capsys.readouterr().out
    assert main(["size_selector", "control=5010", "buttons=4990"]) == 0
