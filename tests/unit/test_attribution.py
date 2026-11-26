"""Failure attribution: does it point at the right variant, and does it admit when it cannot?"""
import pytest

from tools.attribute_failures import attribute, render

pytestmark = pytest.mark.unit

BASE = {"cta_position": "control", "price_display": "control"}


def run(outcome, **variants):
    return {"nodeid": "t", "outcome": outcome, "experiments": BASE | variants}


def test_points_at_the_one_variant_every_failure_shares():
    records = [run("passed"), run("passed", cta_position="top"),
               run("failed", price_display="installments"),
               run("failed", price_display="installments", cta_position="top")]

    rows, notes = attribute(records)

    assert notes == ["Suspect: price_display=installments. All 2 failures ran in it, and none of the 2 runs without it failed."]
    assert (rows[0].experiment, rows[0].variant) == ("price_display", "installments")


def test_failures_in_all_control_are_not_blamed_on_an_experiment():
    _, notes = attribute([run("failed"), run("failed", cta_position="top"), run("passed", price_display="installments")])
    assert "not an experiment" in notes[0]


def test_says_so_when_two_variants_always_ran_together():
    records = [run("passed"), run("failed", cta_position="top", price_display="installments")]
    _, notes = attribute(records)
    assert "always ran together" in notes[-1]


def test_flaky_runs_are_reported_but_not_counted_as_failures():
    records = [run("flaky", cta_position="top"), {"nodeid": "s", "outcome": "skipped", "experiments": None}]
    rows, notes = attribute(records)
    assert rows == []
    assert notes == ["1 test(s) passed only on a retry (flaky): t", "No failures."]


def test_report_is_markdown_with_a_table():
    report = render(*attribute([run("passed"), run("failed", price_display="installments")]))
    assert report.startswith("## Failure attribution") and "| price_display | installments | 1/1 | 0/1 |" in report
