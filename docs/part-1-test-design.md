# Part 1: Test design for a PDP with concurrent experiments

**Approach in one line:** force the variants instead of guessing them, verify the page served
what was forced, and describe the page by *capabilities* (what must be there) rather than by
layout (where it is), with the expected capabilities derived from the experiment config.

## 1. Detecting and handling variants

| Signal | Used for | Why |
|---|---|---|
| Override cookie `xp_override=cta_position:sticky,...` (or `?xp=`) | **Setting** the variant in every test | Tests must not depend on random allocation. Same mechanism QA uses by hand; LaunchDarkly / Optimizely offer equivalents (user targeting, forced variations, a test user context). |
| `<body data-experiments='{...}'>` | **Verifying** in UI tests | The page states what it rendered. If it differs from what was forced, the test fails as *override not applied*, an environment problem, not as a confusing "element not found". |
| `GET /api/assignments`, header `X-Experiments` | API tests, debugging, logs | The same truth outside the browser. |
| Bad override → HTTP 400 | Typos in tests | A misspelt variant silently testing the default would be the worst outcome. |

Detection by DOM sniffing ("is the CTA sticky?") is deliberately *not* how variants are chosen:
it couples tests to layout, the thing that keeps changing. It is used only for the one place a
variant changes structure (see section 3).

**Code:** `tests/framework/experiment_context.py`, `app/experiments.py` (`parse_overrides`, `assign`).

## 2. Core flows, independent of layout

`tests/ui/test_pdp_core_flows.py` runs four behaviours on every combination of the matrix:

| Test | Checks |
|---|---|
| `test_page_shows_exactly_the_modules_its_variants_promise` | Present capabilities equal the expected set: required ones (title, price, size, Add to cart) plus what the variants add, minus what they remove on purpose |
| `test_title_and_price_match_the_catalog` | What the shopper sees equals the product API (presentation may change, the price may not) |
| `test_choosing_a_size_and_adding_to_cart_adds_one_item` | Size + Add to cart → status, header count, and the cart line in the API at the catalog price |
| `test_add_to_cart_without_a_size_asks_for_one` | Validation message, nothing added |

The tests read as product behaviour. None of them knows where the CTA is or whether the size
control is a dropdown.

## 3. Staying stable through UI changes

* **Locators by test id and accessible role**, never by CSS path or position. A variant may move
  or restyle an element; it keeps its `data-testid`. The test ids for every capability live in one
  place (`app/contract.py`) shared by templates and tests.
* **Exactly one CTA, wherever it is.** `add_to_cart()` asserts one match, scrolls it into view and
  clicks; the inline, top and sticky variants are the same element to the test.
* **Same job, different structure → strategies.** The size control is a `<select>` in control and
  a radio group of buttons in the `buttons` variant. The page object inspects the container and
  picks `DropdownSizeSelector` or `ButtonSizeSelector`; tests call `choose_size("M")`. A third,
  unknown structure fails with the variants named, instead of a timeout.
* **Web-first assertions and auto-waiting** (`expect(...).to_have_text`), no sleeps, a 5 s default
  timeout per action.
* **Isolation:** a browser context per test, a user id per test (so carts never collide), the app on
  a free port.

## 4. Edge cases from the brief

| Edge case | Handling |
|---|---|
| CTA at the top, inline or sticky | One locator by test id; asserted unique; scrolled into view; covered by the matrix |
| Missing element because of an experiment bug | The expected capability set comes from the config. Missing but not removed on purpose → fails, and the **render contract test** catches it for all 54 combinations in under a second, before any browser starts |
| Element removed on purpose (`recommendations=off`) | Expected absent; its presence would fail too |
| Same function, different UI structure | Strategy per structure in the page object, chosen from the DOM |
| A variant changes the price | Cannot: price comes from the catalog; UI and API tests compare against it in every variant |
| Override silently ignored | `verify_served` fails the test as an environment problem with a diff |
| Two experiments interact (sticky CTA over the installments text) | The `main` matrix covers every pair of variants within a page zone |

## 5. Demo: a real experiment bug

`PDP_SEEDED_BUG=installments_hides_price` makes the installments variant forget the main price.

```bash
PDP_SEEDED_BUG=installments_hides_price pytest -m contract --results-json artifacts/contract.json
python -m tools.attribute_failures artifacts/contract.json
```

```text
- Suspect: price_display=installments. All 18 failures ran in it, and none of the 36 runs without it failed.

| Experiment | Variant | Failed with it | Failed without it |
| price_display | installments | 18/18 | 0/36 |
| size_selector | buttons | 9/27 | 9/27 |
```

The UI layer reports the same suspect (2 failures, all in `price_display=installments`, 0 of 28
other runs failed), with a screenshot, the DOM and the variants saved per failed test.

## Trade-offs

* **Config as the contract.** Expected capabilities come from `experiments.yaml`, so a config that
  lies would make tests agree with a bug. Mitigated by the contract tests on the config itself and
  by requiring the experiment owner to declare `adds` / `removes` when the experiment is created.
* **Forcing variants tests what we chose, not what users get.** Allocation is tested separately
  (unit: determinism, weights, independence), and production monitoring watches real traffic.
* **Test ids are a convention developers must keep.** Cheap to enforce: the render contract test
  fails the PR that drops one.
