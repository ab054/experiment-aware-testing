# Experiment-aware test automation for a PDP

Case study answer: **Automating Experiment-Driven UI (E-commerce Platform)**.

This repository is both the write-up and a working implementation: a small Product Detail Page
(PDP) running four A/B experiments at once (72 page versions), an allocation service standing in
for LaunchDarkly / Optimizely, and a test framework built for it. Every number below comes from a
test run, and CI runs on every push.

The sections follow the case study in order. Each answer says what I did, where it is in the code,
and the trade-off.

| Case study asks | Section |
|---|---|
| Context: tests break on layout changes, coverage inconsistent, failures hard to attribute, suites slow and unreliable | [The four problems](#the-four-problems-from-the-context) |
| Part 1: detect or handle variants | [1.1](#11-detecting-and-handling-variants) |
| Part 1: validate core flows (details, pricing, add-to-cart) | [1.2](#12-core-user-flows) |
| Part 1: stay stable despite UI/layout changes | [1.3](#13-staying-stable-despite-uilayout-changes) |
| Part 1: code demonstrating the structure | [1.4](#14-code-structure) |
| Part 1 edge cases: CTA top / bottom / sticky, missing elements, different structures | [1.5](#15-edge-cases) |
| Part 2: variant explosion | [2.1](#21-the-variant-explosion) |
| Part 2: layers (unit, API, integration, UI) | [2.2](#22-test-strategy-across-layers) |
| Part 2: framework design | [2.3](#23-framework-design-for-experiment-aware-testing) |
| Part 2: flakiness and reliability | [2.4](#24-reducing-flakiness-and-improving-reliability) |
| Part 2: CI/CD, what runs when and why | [2.5](#25-cicd-what-runs-when-and-why) |
| Part 2: observability, which experiment caused a failure | [2.6](#26-observability-which-experiment-caused-a-failure) |
| Thought process and trade-offs | [The approach](#the-approach), [Before solving](#before-solving-assumptions-and-questions), [Trade-offs](#trade-offs) |

Also covered, because the live session goes there: [an incident path](#when-a-variant-breaks-production)
and [how AI was used](#using-ai).

---

## The approach

An experiment raises three different questions, and each needs its own kind of test:

| Question | Kind of test | Marker | Runs on | Owned by |
|---|---|---|---|---|
| Did we break the product for the users in **no** experiment? | **Out of bucket**: the plain page most users see | `@pytest.mark.out_of_bucket` | all-control only | QA, permanent |
| Does the **new feature** work for users **in** the bucket? | **Experiment test**: what this variant is for (the sticky CTA stays in view while scrolling; installments are a quarter of the price) | `@pytest.mark.experiment("cta_position", "sticky")` | only combinations with that variant on | the team running the experiment |
| Does the experiment break **the shared flows** for users in the bucket? | **Core flows**: details, price, add to cart, in every bucket | none | every combination in the tier | QA, permanent |

Why all three. Core flows alone stay green when a variant silently degrades into control: if the
sticky CTA stops sticking, it is still there and still clickable. I checked exactly that: with the
sticky style removed, all 36 core-flow runs passed and only
`test_sticky_cta_stays_in_view_while_scrolling` failed. The same for installments computed as a
third of the price instead of a quarter.

**Tests live and die with their experiment.** An experiment test is written with the experiment.
When it ends, the winning variant becomes the new control and its test moves into the core
flows; the losing variants are deleted together with their tests. Without that rule the suite
grows as fast as the experiments do. `tests/contract/test_experiment_coverage.py` enforces the
start of the cycle: a pull request that adds a variant without an experiment test fails.

**Not the full matrix.** Four experiments make 72 page versions; ten would make 59,049. So:
everything is checked cheaply (the render contract renders all 72 without a browser), and the
browser runs a selection that grows with the pipeline stage: control, each variant on its own,
then every pair of variants that share a zone of the page, then a seeded random sample nightly.
Almost all interaction bugs need two factors, which pairs cover. Details in [2.1](#21-the-variant-explosion).

**Allocation, and the salt.** A user's variant is `hash(salt, experiment, user id)` mapped onto the
weights. It is deterministic: the same user always sees the same variant, with nothing stored.
The experiment key in the hash makes experiments independent. The **salt** is a string mixed
into the hash; without it the same users would land in the first 20% of every experiment and be
the test subjects every time. Changing the salt reshuffles everyone, which is how an experiment
is restarted from a clean slate.

**Do the right shares of users see each variant?** Two checks:

* Before production: unit tests allocate 20,000 users and compare shares with the weights; and
  `python -m tools.srm --simulate 100000` runs the real allocation code through a chi-square test.
* In production: a **sample ratio mismatch (SRM)** check on real exposure counts per variant
  (`python -m tools.srm cta_position control=40210 top=20110 ...`). If the counts differ from the
  weights more than chance allows (p < 0.001), users are being lost or moved between allocation and
  the page: a variant that errors before logging, a redirect, a cache. The experiment cannot be
  analysed, and it is often the first sign that a variant is broken in production.

**And in production itself:** the same tests run against production with test users targeted
into a variant (in bucket) and test users in control (out of bucket), every few minutes; errors
and add-to-cart rate are tagged with the variant, and a variant drifting from control alerts.

---

## Before solving: assumptions and questions

I had no access to the real platform, so I made these assumptions. In the live session I would
check them first, because several of them change the design.

| Question I would ask | Assumption made here | What changes if it is wrong |
|---|---|---|
| Can the flag platform force a variant for a test user in test environments? | Yes (LaunchDarkly targeting / test contexts, Optimizely forced variations) | Without it, tests must detect the variant and branch; much weaker. I would push for forcing first. |
| How many experiments run at once on the PDP, and how long do they live? | A handful, weeks each | Dozens of long-lived ones make the render contract and experiment retirement even more important. |
| Who creates experiments, and is there a launch checklist? | Product teams, with a review step | The capability declaration (what a variant adds or removes) has to live in that checklist. |
| Can we require stable test ids on key elements? | Yes, as a team convention | Fall back to accessible roles and names, which this framework already prefers. |
| Mobile vs desktop traffic? | Desktop only here | Mobile becomes a matrix dimension; sticky CTAs matter most there. |
| Current suite runtime, flaky rate, and how failures are triaged today? | Unknown | Sets the baseline for the measures in the incident section. |

**Time box.** The guide asks for under three hours and a clear approach over a polished
product. So the app is deliberately minimal; the effort went into the framework, the layering and
the explanations.

---

## The four problems from the context

| Problem | Answer here | Evidence |
|---|---|---|
| UI tests frequently break due to layout changes | Locate by test id and accessible role, never by position; behaviour assertions; strategies for controls whose structure varies | The same 4 tests pass on all 4 CTA positions and both size-selector structures |
| Test coverage is inconsistent across variants | Every one of the 72 versions is checked by the render contract on every PR; the browser runs a tiered matrix that covers every variant on PR and every pair of interacting variants on main; every variant must have a test of what it is for, and a PR that adds a variant without one fails | `tests/contract`, `tools/variant_matrix.py`, `tests/ui/test_experiment_features.py` |
| Failures are hard to attribute to specific experiments | Every result carries its variants; an attribution report compares failure rates with and without each variant | Planted bug → "Suspect: `price_display=installments`. All 24 failures ran in it, and none of the 48 runs without it failed." |
| Regression suites become slow and unreliable | Checks pushed to the cheapest layer, tiered matrix, parallel runs, forced and verified variants, isolated data, retries recorded as flaky | 208 tests without a browser in ~3 s; UI 46 runs on PR in ~12 s; docs-only PRs start no test job; no flaky runs in repeated runs |

---

## Part 1: Coding / Test Design

### 1.1 Detecting and handling variants

**Approach: force, verify, record. Never guess.**

| Signal | Role | Where |
|---|---|---|
| **Feature flags** | The experiment config (`app/experiments.yaml`) is the flag definition: variants, weights, zone, and the page capabilities each variant adds or removes. Allocation is deterministic: hash(salt, experiment, user) → bucket → variant. | `app/experiments.py` |
| **Cookies** | Tests **set** variants with an override cookie, `xp_override=cta_position:sticky,price_display:installments,...` (same as `?xp=`). An unknown experiment or variant is rejected with HTTP 400, so a typo cannot silently test the default. | `tests/framework/experiment_context.py` |
| **DOM** | Tests **verify** with `<body data-experiments='{...}'>`. If the page did not serve what was forced, the test fails as *override not applied*, with a diff, instead of a confusing "element not found" later. | `ExperimentContext.verify_served` |
| **API** | `GET /api/assignments` and the `X-Experiments` response header give the same truth outside the browser, for API tests, logs and debugging. | `app/main.py` |

Every test records its variants on its result (results JSON, JUnit, Allure labels).

**Trade-off.** Forcing tests the variants we choose, not what real users get. Allocation itself
is therefore tested separately (deterministic per user, follows the weights within 1.5 points on
20,000 users, experiments independent of each other), and real traffic is a monitoring job (2.5).

### 1.2 Core user flows

`tests/ui/test_pdp_core_flows.py`, run once per variant combination of the selected matrix:

| Flow | Test | Checks |
|---|---|---|
| Product details | `test_page_shows_exactly_the_modules_its_variants_promise` | What is on the page equals what the variants promise: required capabilities + what variants add − what they remove on purpose |
| Pricing | `test_title_and_price_match_the_catalog` | Title and price on the page equal the product API. Variants change how the price is shown, never what it is. |
| Add to cart | `test_choosing_a_size_and_adding_to_cart_adds_one_item` | Size, then Add to cart: status message, header count, and the cart line in the API at the catalog price |
| Add to cart, negative | `test_add_to_cart_without_a_size_asks_for_one` | Validation message, nothing added |

These four prove that nothing broke **in any bucket**. What each variant is *for* (the sticky CTA
stays in view, installments are a quarter of the price, the top CTA sits above the title) is
checked by one experiment test per variant in `tests/ui/test_experiment_features.py`, and the
plain page by the out-of-bucket tests. See [The approach](#the-approach).

Pricing is also covered below the UI: `tests/api/test_api.py` adds to cart in every variant of the
PR matrix and checks the charged price is the catalog price.

### 1.3 Staying stable despite UI/layout changes

* **Contract of test ids.** Every capability has one test id, defined once in `app/contract.py`
  and shared by templates and tests. A variant may move or restyle an element; it keeps its test id.
  Dropping one fails the render contract test on the PR that dropped it.
* **Behaviour, not layout.** Tests say "price matches the catalog" and "Add to cart adds one
  item". The page object finds the elements.
* **Strategies for structure.** Where a variant changes a control's structure, the page object
  detects which structure is on the page and uses the matching strategy (1.5).
* **Expected modules from config.** The set of elements a page must show comes from the variants'
  declarations, so a new variant needs a config line, not a test rewrite.
* **Web-first assertions and auto-waiting** (`expect(...).to_have_text`), no sleeps, 5 s default timeout.

**Trade-off.** The config is the oracle for "what should be on the page". A wrong declaration
would make tests agree with a bug. Mitigations: contract tests on the config itself (weights,
control present, only known capabilities, nothing required removed), and the declaration is
reviewed with the experiment at launch.

### 1.4 Code structure

```text
app/                          the system under test (minimal on purpose)
  experiments.yaml            experiments: variants, weights, zone, adds/removes capabilities
  experiments.py              allocation, overrides, capabilities
  contract.py                 capability -> test id, shared with the tests
  main.py, templates/         the PDP, product/cart/assignments APIs
tests/
  framework/                  experiment context, page object, app server, results plugin
  unit/  contract/  api/  ui/ one folder per layer; every test carries its layer marker
    ui/test_pdp_core_flows.py        core flows, in every bucket
    ui/test_experiment_features.py   out-of-bucket page, and what each variant is for
  triage/                     the AI triage bot, tested with a fake model
tools/
  variant_matrix.py           which combinations each pipeline tier runs
  attribute_failures.py       which variant the failures point at
  select_jobs.py              which CI jobs a pull request needs
  srm.py                      sample ratio mismatch: do variants get their configured share of users
triage/                       AI triage of failed tests (see Using AI)
```

The core of the framework, as a test sees it:

```python
# tests/ui/conftest.py: one run per combination of the selected matrix tier
@pytest.fixture
def pdp(page, app_server, experiment) -> ProductPage:
    product_page = ProductPage(page, app_server.base_url).open(SKU)   # forced via cookies
    experiment.verify_served(product_page.served_experiments())       # proven from the DOM
    return product_page

# tests/ui/test_pdp_core_flows.py: no layout knowledge at all
def test_choosing_a_size_and_adding_to_cart_adds_one_item(pdp, app_server, experiment):
    pdp.choose_size("M")      # dropdown or buttons, whichever this variant renders
    pdp.add_to_cart()         # inline, top, bottom or sticky
    expect(pdp.cart_count()).to_have_text("1")
```

### 1.5 Edge cases

**CTA button location varies (top, bottom, sticky).** `cta_position` has four variants:
`control` (inline, under the size selector), `top` (above the product), `bottom` (end of the page,
below the fold), `sticky` (a bar fixed to the viewport). `ProductPage.add_to_cart()` locates it by
test id, asserts there is **exactly one**, scrolls it into view, checks it is visible, and clicks.
The render contract also asserts exactly one CTA in all 72 versions, so a variant that renders two
(or none) fails before any browser runs. Each position also has its own experiment test: `top` is
above the title, `bottom` comes after everything else, `sticky` stays in view while the page
scrolls.

**Missing elements due to experiment bugs.** The expected elements come from the config:
`recommendations=off` removes the module on purpose, so its absence passes and its presence
would fail. A required element missing for any other reason fails, with the variants named. This is
caught at two levels: the render contract (all 72 versions, about a second) and the UI tests. The
page object gives a clear message instead of a timeout ("the main price is not on the page").

**Different UI structures for the same functionality.** `size_selector` renders a `<select>` in
`control` and a radio group of buttons in `buttons`. The page object inspects the container and
picks `DropdownSizeSelector` or `ButtonSizeSelector`; tests call `choose_size("M")`. An unknown
third structure fails with the served variants named.

Two more I added: **an override that is silently ignored** (caught by `verify_served`) and
**a variant that changes the price, not just its display** (caught by UI and API checks against
the catalog).

### 1.6 Demo: a real experiment bug, caught and attributed

`PDP_SEEDED_BUG=installments_hides_price` plants a realistic bug: the installments variant forgets
the main price.

```bash
PDP_SEEDED_BUG=installments_hides_price pytest -m contract --results-json artifacts/r.json
python -m tools.attribute_failures artifacts/r.json

pytest -m ui --html artifacts/report.html --self-contained-html     # HTML report with variants
playwright show-trace artifacts/ui/<failed test>/trace.zip         # step-by-step replay of a failure
python -m tools.select_jobs --files README.md app/templates/pdp.html  # which CI jobs a change needs
python -m tools.srm --simulate 100000                               # do variants get their share of users?
pytest -m ui -k experiment_features --headed --slowmo 400           # watch the per-variant tests
```

```text
- Suspect: price_display=installments. All 24 failures ran in it, and none of the 48 runs without it failed.

| Experiment    | Variant      | Failed with it | Failed without it |
| price_display | installments | 24/24          | 0/48              |
```

The UI layer names the same suspect (2 failures, 0 of 32 other runs), and saves a screenshot, the
DOM and `variants.json` for each failed test. In CI, a manual run with the bug selected puts this
table in the run summary.

---

## Part 2: Strategy & Framework Design

### 2.1 The variant explosion

N experiments with k variants each make k^N page versions: here 4 × 3 × 2 × 3 = **72**; ten
three-way experiments would make 59,049. Running every UI test on every version is impossible and
mostly redundant. **Check everything cheaply; run the browser selectively.**

| Where | What | Size here | Time |
|---|---|---|---|
| Render contract (server-side, no browser) | **All** versions keep the page contract | 72 versions | ~1 s together with unit and API |
| UI, `pr` tier | All-control, then **each variant on its own** | 9 versions × 4 flows = 36 runs | ~12 s |
| UI, `main` tier | + **every pair of variants within a page zone** (all-pairs) | 18 versions, 72 runs | ~12 s |
| UI, `nightly` tier | + all pairs across experiments + a **random sample** seeded by date (printed for replay) | 30 versions, 120 runs | ~16 s parallel |

On top of these core-flow runs, the out-of-bucket tests run once (all-control) and each experiment
test runs only on the versions with its variant on: 46 / 101 / 187 browser runs in total per tier.

Why pairs: most interaction bugs need two factors (a sticky CTA covering the installments text).
All-pairs covers every two-factor combination with a handful of versions. **Zones** keep it
focused: an experiment below the fold does not interact with the buy box.

Two levers for a real platform: run UI only for experiments **touched by the PR** (from the flag
config or template diff), and **retire finished experiments quickly**. Every experiment removed
divides the space by k.

`python -m tools.variant_matrix --tier main --list` prints the set and why.

**It already earned its keep.** I treated the page zones as independent, so a buy-box experiment
and the below-the-fold recommendations meet only in the nightly all-pairs run. That run failed:
the `bottom` CTA test asserted "below the fold", but with `recommendations=off` the page is short
and the CTA fits on the first screen. The product was right and the test had baked in a page
length that another experiment controls. The fix asserts order instead of position on the screen.
It is the kind of cross-zone interaction the nightly tier exists for.

**Trade-off.** Pairwise misses bugs that need three variants at once. The nightly random sample
is the safety net for those, and production monitoring by variant is the last one.

### 2.2 Test strategy across layers

The rule: **each check on the cheapest layer that can catch it**.

| Layer | Here | What it owns | Count |
|---|---|---|---|
| Unit | `tests/unit`, `tests/triage` | Allocation (deterministic, weights, independence, disabled experiments, overrides, YAML pitfalls), sample ratio mismatch, matrix coverage and per-test selection, attribution, CI job selection, the triage bot with a fake model | 101 |
| Integration (contract) | `tests/contract` | The app rendered with the real config, in-process, for all 72 versions; the config itself is valid; every variant has an experiment test | 91 |
| API | `tests/api` | Price, sizes and cart are the same in every variant; assignments stable per user and exposed in DOM, API and header; bad overrides rejected | 16 |
| UI | `tests/ui` | Core flows on the selected matrix, out-of-bucket page, and one test per variant of what it is for | 46 / 101 / 187 runs |

"A variant forgot the price" is a contract check. "A variant charges a different price" is an
API check. The browser is for what only a browser can show: the flow works for a shopper.

**Trade-off.** The render contract checks presence in HTML, not visibility (a CSS bug could hide
an element). The UI tests check visibility for the flows that matter, on the tiered matrix.

### 2.3 Framework design for experiment-aware testing

| Piece | What it does | File |
|---|---|---|
| Experiment context | Force → verify → record, for every UI test | `tests/framework/experiment_context.py` |
| Capability model | Variants declare what they add or remove; tests assert against that | `app/experiments.py`, `app/contract.py` |
| Page object with strategies | Elements by test id and role; strategy per control structure | `tests/framework/product_page.py` |
| Matrix tiers | One option, `--matrix` with smoke, pr, main or nightly; the same tests serve every pipeline stage | `tools/variant_matrix.py`, `tests/ui/conftest.py` |
| Test kinds by marker | `experiment(key, variant)` runs a test only where that variant is on; `out_of_bucket` only on all-control; no marker: every combination | `tools/variant_matrix.py` (`for_test`), `tests/ui/conftest.py` |
| Results with variants | One JSON record per test (outcome, retries, variants), JUnit, Allure labels `experiment=key=value` | `tests/framework/results.py` |
| Failure artifacts | Screenshot, DOM, `variants.json` and a Playwright trace per failed test, also on setup failures | `tests/ui/conftest.py` |
| HTML report | pytest-html report with a **Variants** column on every row | `conftest.py` |
| AI triage | Diagnosis and a verified fix proposal per failed test function, as a PR comment | `triage/` |
| Layer markers | Every test must declare unit / contract / api / ui, enforced at collection | `conftest.py` |

At company scale this becomes a small internal library. The experiment context wraps the real
flag SDK (LaunchDarkly test contexts / Optimizely forced variations). Product teams add a page
object and the capability declaration when they launch an experiment. QA owns the library and
the gates.

### 2.4 Reducing flakiness and improving reliability

| Cause of flakiness | How it is removed |
|---|---|
| Random variant allocation | Forced and verified variants; a wrong variant fails as an environment problem |
| Shared state | A browser context, a user id (and so a cart) per test; app on a free port; parallel-safe (`-n auto` in CI) |
| Timing | Auto-waiting locators, web-first assertions, no sleeps; the app server is awaited on `/health` |
| Order dependence | Every test sets up its own data; nothing reads another test's output |
| Randomness | Only in the nightly sample, seeded and printed |
| Hidden instability | **One retry in CI, recorded as `flaky`, never as a clean pass**; flaky tests are listed in the run summary |

In a larger setup I would add a flaky rate per test over a rolling window, quarantine with an
owner and an expiry date, and never quarantine a test that fails every time (that is a bug). I
built that in an earlier project and would reuse it.

**Trade-off.** Retrying at all can mask a real intermittent bug. That is why a retried pass is
counted and reported, not hidden.

### 2.5 CI/CD: what runs when, and why

| When | What runs | Why |
|---|---|---|
| Every pull request | Job selection first: docs-only changes start no test job, pure-logic changes skip the browser. Then unit + contract (all 72 versions) + API; UI on the `pr` tier, in parallel. On failure, AI triage comments on the PR | Minutes; blocks merge; every variant seen at least once |
| Merge to main | Same, UI on the `main` tier | Catches interactions between variants before deploy |
| Nightly | UI on the `nightly` tier | Broad coverage off the critical path; a failure opens a ticket, not a red PR |
| Experiment launch or ramp-up | Contract + UI for that experiment's variants, against staging with the real flag service | The riskiest moment in an experiment's life |
| Production | A synthetic shopper per live variant (in bucket, through targeting) and one in control (out of bucket): view PDP, add to cart, no checkout. Errors and add-to-cart rate tagged by variant. A sample ratio mismatch check on exposure counts every few hours (`tools/srm.py`) | What tests cannot see: real data, real traffic, real targeting |

Implemented in `.github/workflows/ci.yml`: a selection job (`tools/select_jobs.py`: first matching
rule wins, anything unknown or any non-PR run selects everything), the fast and UI jobs in
parallel, AI triage when a test failed on a PR, and one stable **CI result** check that gates
merge (a skipped job counts as passed, a failed one does not). The run summary shows the
selection, the matrix, the attribution and where the reports are. A manual run can pick any tier
and plant the demo bug.

**Trade-off.** Running fast and UI jobs in parallel spends browser minutes even when the contract
already failed. I chose wall-clock feedback over runner cost; gating UI on the fast job is a
one-line change if cost matters more.

### 2.6 Observability: which experiment caused a failure

* **Every result knows its variants**: results JSON, JUnit, Allure labels, and `variants.json`
  next to each screenshot and DOM snapshot.
* **Attribution report** (`tools/attribute_failures.py`): for each experiment=variant, failures
  among runs with it vs. without it. It names a suspect when one variant explains every failure.
  It also says honestly when two variants always ran together (confounded) or when all-control
  fails too (not an experiment problem).
* **Reports**: the HTML report has a Variants column on every test; each failed UI test keeps a
  Playwright trace (`playwright show-trace trace.zip`: every step with DOM snapshot, network and
  console).
* **AI triage** on a failed PR: one comment with the attribution on top, then per failed test
  function its variants, a category (`experiment_bug`, `app_regression`, `test_bug`, ...), the
  evidence, and a proposed patch that was applied in a scratch copy and re-run.
* **Over time**: Allure or a dashboard filtered by `experiment` label shows which variants fail
  most and which are flaky.
* **Sample ratio mismatch** (`tools/srm.py`): when a variant's share of users drifts from its
  weight, something between allocation and the page is losing users in that variant.
* **In production**: the same idea on telemetry. Tag errors and add-to-cart conversion with the
  assignment, and alert when a variant departs from control.

---

## Trade-offs

| Decision | Chosen | Instead of | Why |
|---|---|---|---|
| Getting into a variant | Force it with an override, then verify | Detect what the page served and branch | Deterministic, reproducible, and no layout logic in tests |
| What tests assert | Capabilities and behaviour | Layout and visual position | Survives the layout changes experiments exist to make |
| Expected elements | Declared per variant in the config | Hard-coded per test | One line per new variant; the cost is that the config must be right |
| Coverage of combinations | All versions in the render contract; tiered subset in the browser | Every version in the browser | Seconds instead of hours; pairwise misses three-way bugs, which the nightly sample and monitoring backstop |
| Per-variant tests | One experiment test per variant, required by a contract test, deleted with the variant | Only generic core flows | Core flows cannot see a variant that silently stops doing its job; the cost is a test to write and retire with each variant |
| Retries | One, counted as flaky | None, or several silent ones | Measures instability without hiding it |
| Fast and UI jobs | In parallel | UI after fast | Faster feedback, more runner minutes |
| Visual regression | Not included | Screenshot diffs | Experiments change visuals by design; diffs would be noise. Screenshots are kept as evidence. |
| Scope | Minimal app, real framework | A realistic shop | Time box; the framework is what transfers |

---

## When a variant breaks production

The live session is likely to ask what happens when this fails anyway, for example "variant B
of the CTA experiment broke add-to-cart for 20% of users".

1. **Clarify.** Which variant, what share of traffic, which revenue path, since when, what
   changed (experiment ramp, deploy, flag edit), which devices.
2. **Stabilize (hours to days).** Set the variant to 0% or turn the experiment off: the flag
   platform is the fastest rollback there is. Confirm with the synthetic shopper. Tell support
   and the experiment owner. Add a targeted test reproducing it, usually a render contract or
   page object check, so it cannot come back.
3. **Root cause.** How it escaped. Typical answers in this design: the variant was not in the
   matrix tier that ran, its capabilities were not declared, it was tested on desktop only, or
   targeting in production differed from the override in test.
4. **Long-term plan (weeks to quarters).** Gate experiment launch on contract + UI for its
   variants (owner: QA platform). Make capability declarations required by the flag tooling
   (owner: experimentation team). Add a mobile viewport to the matrix (owner: QA). Production
   alerts by variant (owner: SRE).
5. **Team.** QA owns the framework, gates and attribution. Product teams own page objects and
   declarations for their experiments. SRE owns synthetics and alerting. Product decides whether
   a variant lives or dies. I scale through the library and the launch checklist, not by writing
   every test myself.
6. **Measure.** Leading: share of live experiments with declared capabilities and matrix
   coverage, PR feedback time, flaky rate. Lagging: production incidents traced to experiments,
   time to detect, time to roll back.

---

## Using AI

**Where it sped me up.** Scaffolding the app and the framework, enumerating edge cases, writing
the first draft of tests and of this document, and summarising failures. I worked with Claude as
a pair: it committed to this repository through GitHub, and I reviewed every change as a PR.

**How I verified it, and where I would not rely on it.**
* Nothing is claimed here that a test run did not show. The numbers come from runs, and the
  planted bug proves the tests catch a real defect and attribution names it.
* Tests caught a bug in the AI-written code that reading did not: an unquoted `off` in YAML
  became the boolean `False`, so the variant was called `False`. There is now a test for it.
* I would not rely on AI for test oracles (expected values come from the spec, never from the
  current output), for deciding what risk is acceptable, or for anything that merges itself.

**How I would roll it out to a team.** AI drafts, people own. Suggestions arrive as PRs or
comments, never auto-merged. Prompts are versioned like code. Acceptance rate and wrong
suggestions are measured before widening use. Good first uses: failure triage summaries on red
CI runs, test scaffolds from a page object, and coverage-gap review against the capability list.
**In this repository: AI triage of failed tests** (`triage/`, the `AI failure triage` CI job).
When a test fails on a pull request:

1. **Bundle** (plain Python): each failure with its traceback, test source, variants, the page
   HTML at the moment of failure, and the attribution report.
2. **Prefilter** (plain Python): known environment problems (no browser, override not applied)
   are labelled without a model call.
3. **Diagnose**: one model call per failed *test function* (the same test failing in 24 variant
   combinations is one problem), capped at 5 per run; versioned prompt; the answer must match a
   JSON schema; credentials are scrubbed before anything leaves; PR text is fenced as data.
4. **Verify** (plain Python): the patch is checked against rules (an app fix may not touch
   tests, nothing in CI or the bot itself), applied in a scratch copy, and the failed test is
   re-run there, UI tests included. Only then is it called "fix verified".
5. **Report**: one PR comment, updated in place. It never pushes, commits or merges.

Its tests use a fake model; one of them runs the whole path on the real repository with the
planted bug and checks that the proposed template fix is verified. It needs an
`ANTHROPIC_API_KEY` repository secret; without one, the comment says so.

**A real run, and what it took to get there.** [PR #5](../../pull/5) is a demo: a refactor
described as "no visual change" that merges the price and installments conditions into one
`if/elif`, which quietly drops the price in the installments variant. 27 test runs failed in 4
test functions. The bot's runs on it:

| Run | Diagnoses | Fixes verified | What was wrong, and the fix |
|---|---|---|---|
| 1 | 0 of 4 usable | 0 | Answers were cut off at the token limit, and a greedy `{.*}` match ended inside a Jinja patch full of braces. Fixed: more tokens, parse the first complete JSON object, name truncation clearly (PR #6). |
| 2 | 4 of 4 right (`experiment_bug`, correct cause) | 2 | Two correct patches had miscounted `@@` hunk headers, a common model mistake. Fixed: retry `git apply --recount` (PR #7). |
| 3 | 4 of 4 right | **4**, UI tests re-run in the browser | ([comment](../../pull/5#issuecomment-7210716106)) |

This is one bug, not a benchmark, so no accuracy is claimed. It does show the point of the
design: the model's output is never trusted until plain code has checked and re-run it, and
each failure of the bot was found by looking at its real output, then fixed with a test.
I first opened the demo with a description that named the bug ([PR #4](../../pull/4)), which
would have handed the model the answer, so I closed it and reopened with a neutral one.

---

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
playwright install chromium

pytest                                   # everything: 254 tests
pytest -m "unit or contract or api"      # no browser: 208 tests, about 3 s
pytest -m ui --matrix main -n 4          # the browser on the main tier, in parallel
pytest -m ui --matrix smoke --headed --slowmo 500    # watch the tests drive a visible browser

python -m tools.variant_matrix --tier main --list

PDP_SEEDED_BUG=installments_hides_price pytest -m contract --results-json artifacts/r.json
python -m tools.attribute_failures artifacts/r.json

pytest -m ui --html artifacts/report.html --self-contained-html     # HTML report with variants
playwright show-trace artifacts/ui/<failed test>/trace.zip         # step-by-step replay of a failure
python -m tools.select_jobs --files README.md app/templates/pdp.html  # which CI jobs a change needs

uvicorn app.main:app --reload            # http://localhost:8000/product/MC-001?xp=cta_position:sticky
```

`docker build -t pdp . && docker run -p 8000:8000 pdp` runs the app as it would be deployed.

## Limits and next steps

* The PDP and the flag service are stand-ins. With LaunchDarkly or Optimizely, forcing would use
  their test contexts or forced variations, and capability declarations would sit next to the flag.
* Desktop viewport only. Next: a mobile viewport as a matrix dimension, where sticky and bottom CTAs matter most.
* PR targeting (run UI only for experiments the diff touches) is described, not implemented; the
  `pr` tier is small enough here to run in full. Job selection is coarse on purpose (two jobs).
* The AI triage has been exercised on the planted bug, not benchmarked: there is no accuracy
  figure, and none is claimed.
* Flaky history over time and quarantine with an owner are described (2.4), not built here.
* No production synthetics or variant-tagged monitoring; described in 2.5 and 2.6.
