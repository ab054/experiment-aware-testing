"""How each page capability is found in the DOM.

Shared by the app's templates (they must render these test ids) and by the tests (the render
contract test and the page object). Test ids are the stable interface between experiments and
automation: a variant may move, restyle or restructure an element, but it keeps its test id.
"""

CAPABILITY_SELECTORS = {
    "title": '[data-testid="product-title"]',
    "price": '[data-testid="price"]',
    "compare_at_price": '[data-testid="compare-at-price"]',
    "installments": '[data-testid="installments"]',
    "size_selector": '[data-testid="size-selector"]',
    "add_to_cart": '[data-testid="add-to-cart"]',
    "recommendations": '[data-testid="recommendations"]',
}

# Every capability an experiment can switch on or off must be findable.
ALL_CAPABILITIES = frozenset(CAPABILITY_SELECTORS)
