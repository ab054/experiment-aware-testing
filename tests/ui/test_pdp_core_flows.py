"""Core shopper flows on the product page, run once per variant combination of the matrix.

The tests describe behaviour, not layout: they say "the price matches the catalog" and "a size
and Add to cart put one item in the cart", and the page object finds the elements wherever the
variant put them. The expected set of modules comes from the experiment config, so a module a
variant removes on purpose is fine, and a module missing for any other reason is a failure.
"""
import httpx
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.ui


def test_page_shows_exactly_the_modules_its_variants_promise(pdp, experiment):
    missing = experiment.expected_capabilities - pdp.present_capabilities()
    unexpected = pdp.present_capabilities() - experiment.expected_capabilities
    assert not missing, f"missing on the page: {sorted(missing)}"
    assert not unexpected, f"on the page but not promised by any variant: {sorted(unexpected)}"


def test_title_and_price_match_the_catalog(pdp, app_server):
    product = httpx.get(f"{app_server.base_url}/api/product/MC-001").json()

    assert pdp.title() == product["title"]
    assert pdp.price() == pytest.approx(product["price"])


def test_choosing_a_size_and_adding_to_cart_adds_one_item(pdp, app_server, experiment):
    pdp.choose_size("M")
    pdp.add_to_cart()

    expect(pdp.cart_status()).to_have_text("Added to cart")
    expect(pdp.cart_count()).to_have_text("1")
    cart = httpx.get(f"{app_server.base_url}/api/cart", cookies={"uid": experiment.user_id}).json()
    assert [(line["sku"], line["size"], line["unit_price"]) for line in cart["lines"]] == [("MC-001", "M", 50.0)]


def test_add_to_cart_without_a_size_asks_for_one(pdp):
    pdp.add_to_cart()

    expect(pdp.form_error()).to_have_text("Please choose a size")
    expect(pdp.cart_count()).to_have_text("0")
