"""Page object for the product page, written to survive experiments.

* Elements are found by test id and accessible role, never by position or CSS layout, so a
  CTA that moves from inline to top to a sticky bar is the same element to the test.
* Where a variant changes the *structure* of a control (a size dropdown vs a group of buttons),
  the page object detects which structure is on the page and uses the matching strategy.
  Tests call `choose_size("M")` and do not care which one it was.
* Optional modules are asked for through capabilities (`has("recommendations")`), so a test
  can tell "removed on purpose by the variant" from "missing because of a bug".
"""
from __future__ import annotations

import json

from playwright.sync_api import Locator, Page, expect

from app.contract import CAPABILITY_SELECTORS


class DropdownSizeSelector:
    def __init__(self, root: Locator):
        self.root = root

    def choose(self, size: str) -> None:
        self.root.get_by_label("Size").select_option(label=size)


class ButtonSizeSelector:
    def __init__(self, root: Locator):
        self.root = root

    def choose(self, size: str) -> None:
        button = self.root.get_by_role("radio", name=size, exact=True)
        button.click()
        expect(button).to_have_attribute("aria-checked", "true")


class ProductPage:
    def __init__(self, page: Page, base_url: str):
        self.page = page
        self.base_url = base_url

    def open(self, sku: str) -> "ProductPage":
        response = self.page.goto(f"{self.base_url}/product/{sku}")
        assert response is not None and response.ok, f"PDP for {sku} returned {response and response.status}"
        expect(self.element("title")).to_be_visible()
        return self

    # --- what the page says about itself -------------------------------------------------
    def served_experiments(self) -> dict[str, str]:
        return json.loads(self.page.locator("body").get_attribute("data-experiments") or "{}")

    def element(self, capability: str) -> Locator:
        return self.page.locator(CAPABILITY_SELECTORS[capability])

    def has(self, capability: str) -> bool:
        return self.element(capability).count() > 0

    def present_capabilities(self) -> frozenset[str]:
        return frozenset(c for c in CAPABILITY_SELECTORS if self.has(c))

    # --- product details -----------------------------------------------------------------
    def title(self) -> str:
        return self.element("title").inner_text().strip()

    def price(self) -> float:
        price = self.element("price")
        expect(price, "the main price is not on the page").to_have_count(1)
        return float(price.get_attribute("data-amount"))

    # --- actions ---------------------------------------------------------------------------
    def size_selector(self) -> DropdownSizeSelector | ButtonSizeSelector:
        root = self.element("size_selector")
        expect(root).to_be_visible()
        if root.get_attribute("role") == "radiogroup":
            return ButtonSizeSelector(root)
        if root.locator("select").count() == 1:
            return DropdownSizeSelector(root)
        raise AssertionError(f"unknown size selector structure for variants {self.served_experiments()}")

    def choose_size(self, size: str) -> None:
        self.size_selector().choose(size)

    def add_to_cart(self) -> None:
        cta = self.element("add_to_cart")
        expect(cta).to_have_count(1)  # exactly one CTA, wherever the variant put it
        cta.scroll_into_view_if_needed()
        expect(cta).to_be_visible()
        cta.click()

    def cart_count(self) -> Locator:
        return self.page.get_by_test_id("cart-count")

    def cart_status(self) -> Locator:
        return self.page.get_by_test_id("cart-status")

    def form_error(self) -> Locator:
        return self.page.get_by_test_id("form-error")

    # --- geometry, for the few tests whose variant *is* about position ---------------------
    def top_of(self, capability: str) -> float:
        box = self.element(capability).bounding_box()
        assert box is not None, f"{capability} is not rendered"
        return box["y"] + self.page.evaluate("window.scrollY")  # page coordinates, not viewport

    def scroll_to(self, where: str) -> None:
        y = "document.body.scrollHeight" if where == "bottom" else "0"
        self.page.evaluate(f"window.scrollTo(0, {y})")
