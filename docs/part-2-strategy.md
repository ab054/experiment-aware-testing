# Part 2: Strategy for an experiment-heavy platform

## 1. Variant explosion

N experiments with k variants give k^N page versions: 4 experiments here make 54; 10 three-way
experiments make 59,049. Running every UI test on each is impossible and mostly redundant. The
strategy is to **check everything cheaply and run the browser selectively**:

| Where | What | Cost |
|---|---|---|
| Render contract (server-side, no browser) | **All** combinations keep the page contract: required elements present, removed ones absent, exactly one CTA | 54 renders in < 1 s; grows linearly in render time, still seconds at thousands |
| UI on the `pr` matrix | All-control + **each variant on its own** | 8 combinations here (1 + Σ(k−1)) |
| UI on the `main` matrix | + **every pair of variants within a page zone** (all-pairs), because experiments on the same zone can interact | 16 here |
| UI on the `nightly` matrix | + all pairs across experiments + a **seeded random sample** of full combinations (seed printed for replay) | 24 here |

Why pairs: most interaction bugs need two factors (sticky CTA over the installments text);
all-pairs covers every two-factor interaction with a handful of combinations. Zones keep it
honest: a recommendations experiment below the fold does not interact with the buy box.

Two more levers in a real system: run the UI only for experiments **touched by the PR** (from the
diff of the flag config or the variant's template), and **retire** finished experiments quickly:
every concluded experiment removed is a factor of k gone from the space.

`python -m tools.variant_matrix --tier main --list` prints the set and why.

## 2. Test layers

| Layer | Here | Owns |
|---|---|---|
| Unit | `tests/unit` | Allocation (deterministic, follows weights, experiments independent, overrides win, bad config rejected), matrix coverage, attribution logic |
| Contract | `tests/contract` | The experiment config is valid; every combination renders the promised elements |
| API | `tests/api` | Price, sizes and cart are the same in every variant; assignments are stable and exposed |
| UI | `tests/ui` | Core shopper flows on the selected matrix, layout-independent |

The rule: put each check on the cheapest layer that can catch it. "Variant forgot the price" is a
contract check, not a UI one. "Variant charges a different price" is an API check. The browser is
for what only a browser can show: the flow works for a shopper.

## 3. Framework design

* **Experiment context** (fixture): force → verify → record. Every UI test runs in a known,
  proven, recorded set of variants.
* **Capability model**: the config says what each variant adds or removes; tests assert behaviour
  against that, never layout.
* **Page objects with strategies** for controls whose structure varies by variant.
* **One contract file** of test ids shared by the app and the tests.
* **Matrix tiers** chosen by a single option (`--matrix pr|main|nightly`), so the same tests serve
  every pipeline stage.
* **Results with variants attached** (JSON, JUnit, Allure labels `experiment=key=value`), the input
  to attribution and dashboards.

At scale this becomes a small internal library: the experiment context and capability model
wrap the real flag SDK (LaunchDarkly test contexts or Optimizely forced variations), and product
teams add a page object and capability declarations when they launch an experiment.

## 4. Flakiness

* Variants forced and verified, never random; a wrong variant fails as an environment problem.
* Isolated data per test (browser context, user id, cart), app on a free port, no shared state.
* Auto-waiting locators and web-first assertions; no sleeps; one short default timeout.
* **One retry in CI, recorded as `flaky`**, never as a clean pass; the run summary lists flaky
  tests. In a larger setup: a flaky-rate per test over a rolling window, quarantine with an owner
  and an expiry, and a fix-or-delete rule (this is what I built in an earlier project, RingPulse).
* Seeded randomness only (nightly sample), with the seed printed.

## 5. CI/CD: what runs when, and why

| Trigger | Runs | Why |
|---|---|---|
| Pull request | Unit + contract (all combinations) + API; UI on the `pr` matrix | Minutes; blocks merge; every variant seen once |
| Merge to main | Same, UI on the `main` matrix | Catches interactions before deploy |
| Nightly | UI on the `nightly` matrix | Broad, slower coverage off the critical path; failures open a ticket, not a red PR |
| Experiment launch or ramp | Contract + UI for that experiment's variants against staging | The riskiest moment for that experiment |
| Production | Synthetic shopper per live variant (add to cart, no checkout), alerts on errors by variant | What tests cannot see: real data, real traffic |

The pipeline (`.github/workflows/ci.yml`) has one stable gate check, runs the fast and UI jobs in
parallel for wall-clock time, and writes the matrix and the attribution to the run summary.

## 6. Observability: which experiment caused a failure

* Every result carries its variants; failures save screenshot, DOM and `variants.json`.
* `tools/attribute_failures.py` compares failure rates with and without each variant and names
  the suspect, or says honestly when two variants are confounded or when all-control fails too.
* Allure labels per experiment let a dashboard filter failures by variant over time.
* In production, the same idea on telemetry: tag errors and add-to-cart conversion with the
  assignment, alert on a variant whose error rate departs from control.

## 7. If a variant breaks add-to-cart in production (incident path)

1. **Clarify:** which variant, what share of traffic, which revenue path, since when, what changed.
2. **Stabilise (hours):** turn the variant off or set it to 0% (the experiment platform is the
   fastest rollback there is); confirm with the synthetic shopper; communicate status.
3. **Root cause:** why did tests miss it? Typical answers map to this design: the variant was not
   in the matrix, its expected capabilities were not declared, a sticky CTA was tested only on
   desktop, or the override worked in test but targeting differed in production.
4. **Prevent recurrence (days):** a test in the right layer (usually contract), the variant
   added to the PR matrix, a launch checklist item.
5. **Long term (weeks to quarters):** experiment launch gated on contract + UI for its variants;
   capability declarations required by the flag tooling; attribution in every run summary.
6. **Team:** QA owns the framework and the gates; product teams own page objects and capability
   declarations for their experiments; SRE owns production synthetics and alerting; product owns
   the decision to kill a variant.
7. **Measure:** leading: share of live experiments with declared capabilities and matrix coverage,
   flaky rate, PR feedback time; lagging: production incidents traced to experiments, time to
   detect and to roll back.

## 8. Using AI

* **Where it helped here:** scaffolding the app and framework, generating the edge-case list,
  drafting these docs, triaging failures. In an earlier project I built a CI bot that diagnoses a
  failure, proposes a patch, applies it in a scratch copy and re-runs the test before commenting.
* **How it is verified:** every claim here is backed by a test that ran; the seeded-bug demo
  shows the tests catch a real defect and attribution names it; code is reviewed like any PR.
  The YAML `off`-as-boolean bug was caught by tests, not by reading.
* **Where not to rely on it:** deciding what to test and what risk is acceptable, test oracles
  (expected values must come from the spec, not from the current output), and anything that
  merges itself.
* **Rolling it out to a team:** AI drafts, humans own; suggestions only, never auto-merge;
  versioned prompts; measure acceptance rate and false fixes before widening use.
