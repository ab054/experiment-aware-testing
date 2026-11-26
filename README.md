# Experiment-aware test automation

A case study answer: how to test an e-commerce product detail page (PDP) when several A/B
experiments run on it at once, so tests stay stable through layout changes, coverage stays
consistent across variants, and a failure points at the experiment that caused it.

It is a working repository: a small PDP with four concurrent experiments, an allocation service
standing in for LaunchDarkly / Optimizely, and a test framework built around them.

```mermaid
flowchart LR
    config["experiments.yaml<br/>variants, weights,<br/>capabilities they add/remove"] --> app["PDP app<br/>allocation + overrides"]
    config --> matrix["variant matrix<br/>pr / main / nightly"]
    matrix --> ui["UI tests (Playwright)<br/>force → verify → record"]
    config --> contract["render contract<br/>all 54 combinations, no browser"]
    ui --> results["results + variants"]
    contract --> results
    results --> attribution["failure attribution<br/>which variant?"]
```

## The answers

* **[Part 1: test design](docs/part-1-test-design.md)**: detecting and forcing variants, core
  flows, staying stable through layout changes, the edge cases (moving CTA, missing elements,
  different structures for the same job), and a demo of a real experiment bug being caught and
  attributed.
* **[Part 2: strategy](docs/part-2-strategy.md)**: variant explosion, layers, framework design,
  flakiness, CI/CD, observability, an incident path, team ownership, measures, and AI use.

## The experiments

| Experiment | Variants | Zone | What the tests must cope with |
|---|---|---|---|
| `cta_position` | control (inline), top, sticky | buy box | Add to cart moves |
| `price_display` | control, strikethrough, installments | buy box | Extra price elements |
| `size_selector` | control (dropdown), buttons | buy box | Same job, different structure |
| `recommendations` | control (grid), carousel, off | below fold | A module removed on purpose |

4 experiments, **54 page versions**. All 54 are checked by the render contract on every pull
request in under a second; the browser runs 8, 16 or 24 of them depending on the pipeline stage.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
playwright install chromium

pytest                                  # everything: 136 tests, about 10 s
pytest -m "unit or contract or api"     # no browser, about 1 s
pytest -m ui --matrix main              # the browser on the main matrix

python -m tools.variant_matrix --tier main --list     # what each tier runs, and why

# a planted experiment bug, and who is to blame
PDP_SEEDED_BUG=installments_hides_price pytest -m contract --results-json artifacts/r.json
python -m tools.attribute_failures artifacts/r.json

uvicorn app.main:app --reload           # http://localhost:8000/product/MC-001?xp=cta_position:sticky
```

## Repository map

| Path | What it is |
|---|---|
| `app/experiments.yaml` | The experiments: variants, weights, zones, capabilities each adds or removes |
| `app/experiments.py` | Deterministic allocation (hash of salt + experiment + user), overrides, capabilities |
| `app/contract.py` | The test id of every capability; shared by templates and tests |
| `app/main.py`, `app/templates/pdp.html` | The PDP, product and cart APIs, assignments exposed in DOM, API and header |
| `tests/framework/` | Experiment context, page object with structure strategies, app server, results plugin |
| `tests/unit/`, `tests/contract/`, `tests/api/`, `tests/ui/` | One folder per layer; every test carries its layer marker |
| `tools/variant_matrix.py` | Which combinations each tier runs (one-at-a-time, all-pairs per zone, seeded sample) |
| `tools/attribute_failures.py` | Failure rates with and without each variant; names the suspect |
| `.github/workflows/ci.yml` | PR, main, nightly and manual (with a planted bug) |

## Results

| Layer | Tests | Time (laptop) |
|---|---|---|
| Unit | 25 | < 1 s |
| Contract | 64 (54 of them one per combination) | < 1 s |
| API | 15 | < 1 s |
| UI, `pr` / `main` / `nightly` matrix | 32 / 64 / 96 runs (4 flows × 8 / 16 / 24 combinations) | 8 / 16 / 22 s |

## Honest limits

* The PDP and the flag service are minimal stand-ins; with LaunchDarkly or Optimizely, forcing
  would use their test contexts or forced variations and the capability declarations would live
  next to the flag.
* Desktop viewport only. A real matrix would add a mobile viewport, where the sticky CTA matters most.
* No visual regression: tests assert behaviour, by design; screenshots are saved as evidence, not compared.
* Built with Claude as a pair (it committed through GitHub, I reviewed every change); see Part 2,
  section 8.
