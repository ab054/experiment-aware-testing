"""What each variant is *for*: one test per non-control variant, plus the out-of-bucket page.

The core-flow tests (test_pdp_core_flows.py) prove nothing broke in any bucket. They would stay
green if the sticky CTA stopped sticking: it is still there and still clickable. These tests
prove the variant does what the experiment is testing, so a variant that silently degrades
into control is caught.

Lifecycle: a test here is written with its experiment and owned by the team running it. When
the experiment ends, the winner's test moves into the core flows (it is the new control) and
the losers' tests are deleted with their variants. `tests/contract/test_experiment_coverage.py`
fails any pull request that adds a variant without a test here.
"""
import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.ui


# --- out of bucket: the page most users see ---------------------------------------------------

@pytest.mark.out_of_bucket
def test_a_user_in_no_experiment_sees_the_plain_page(pdp):
    assert not pdp.has("compare_at_price") and not pdp.has("installments")
    expect(pdp.element("size_selector").locator("select")).to_have_count(1)
    # the CTA sits in the buy box, between the size selector and the status line
    assert pdp.top_of("size_selector") < pdp.top_of("add_to_cart") < pdp.page.get_by_test_id("cart-status").bounding_box()["y"] + 1


# --- cta_position ----------------------------------------------------------------------------

@pytest.mark.experiment("cta_position", "top")
def test_top_cta_is_above_the_product_title(pdp):
    assert pdp.top_of("add_to_cart") < pdp.top_of("title")


@pytest.mark.experiment("cta_position", "bottom")
def test_bottom_cta_comes_after_everything_else(pdp):
    # Order, not "below the fold": how long the page is depends on other experiments. With
    # recommendations=off the page is short and the bottom CTA fits on the first screen; an
    # earlier version of this test asserted the fold and failed nightly on exactly that pair.
    for other in ("title", "price", "size_selector", "recommendations"):
        if pdp.has(other):
            assert pdp.top_of("add_to_cart") > pdp.top_of(other), f"CTA is above {other}"


@pytest.mark.experiment("cta_position", "sticky")
def test_sticky_cta_stays_in_view_while_scrolling(pdp):
    cta = pdp.element("add_to_cart")
    for where in ("bottom", "top", "bottom"):
        pdp.scroll_to(where)
        expect(cta).to_be_in_viewport(ratio=1)


# --- price_display ---------------------------------------------------------------------------

@pytest.mark.experiment("price_display", "strikethrough")
def test_strikethrough_shows_a_higher_crossed_out_price(pdp):
    was = pdp.element("compare_at_price")
    expect(was).to_be_visible()
    assert was.evaluate("e => e.tagName") == "S"  # crossed out, also for screen readers
    assert float(was.get_attribute("data-amount")) > pdp.price()


@pytest.mark.experiment("price_display", "installments")
def test_installments_are_a_quarter_of_the_price(pdp):
    text = pdp.element("installments").inner_text()
    amount = float(re.search(r"4 payments of \$([\d.]+)", text).group(1))
    assert amount == pytest.approx(pdp.price() / 4, abs=0.01)


# --- size_selector ---------------------------------------------------------------------------

@pytest.mark.experiment("size_selector", "buttons")
def test_size_buttons_behave_like_a_single_choice(pdp):
    group = pdp.element("size_selector")
    group.get_by_role("radio", name="S", exact=True).click()
    group.get_by_role("radio", name="L", exact=True).click()

    expect(group.get_by_role("radio", name="L", exact=True)).to_have_attribute("aria-checked", "true")
    expect(group.locator('[aria-checked="true"]')).to_have_count(1)


# --- recommendations -------------------------------------------------------------------------

@pytest.mark.out_of_bucket
def test_recommendation_grid_shows_three_other_products(pdp):
    items = pdp.element("recommendations").get_by_test_id("reco-item")
    expect(items).to_have_count(3)
    assert "Cashmere Crewneck" not in " ".join(items.all_inner_texts())  # never the product itself


@pytest.mark.experiment("recommendations", "carousel")
def test_carousel_puts_recommendations_in_one_row(pdp):
    items = pdp.element("recommendations").get_by_test_id("reco-item")
    expect(items).to_have_count(3)
    rows = {round(box["y"]) for box in (items.nth(i).bounding_box() for i in range(3))}
    assert len(rows) == 1, f"items on {len(rows)} rows"


@pytest.mark.experiment("recommendations", "off")
def test_recommendations_off_leaves_no_trace(pdp):
    expect(pdp.page.get_by_text("You may also like")).to_have_count(0)
    expect(pdp.page.get_by_test_id("reco-item")).to_have_count(0)
