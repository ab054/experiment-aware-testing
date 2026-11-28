"""Which variant combinations to test, per pipeline tier. The answer to "variant explosion".

Four experiments with 3 x 3 x 2 x 3 variants make 54 page versions; ten experiments would make
tens of thousands. Running every UI test on every combination does not scale, and most of it
would test nothing new. Instead:

  * every combination is checked, but cheaply: the render contract test renders each one on the
    server in milliseconds and checks the expected elements are there (tests/contract);
  * UI tests run on a selected set that grows with the tier:

    smoke    all-control, the version most users see
    pr       + each variant on its own (one experiment changed, the rest control)
    main     + every pair of variants of experiments that share a zone of the page, because
               those are the ones that can interact (sticky CTA x installments price)
    nightly  + every pair across all experiments, + a random sample of full combinations
               (seeded by date, printed, so a failure can be replayed)

    python -m tools.variant_matrix            # what each tier runs and why
    python -m tools.variant_matrix --tier main --list
"""
from __future__ import annotations

import argparse
import itertools
import random
from datetime import date

from app.experiments import CONTROL, Config, load

Combo = dict[str, str]
TIERS = ("smoke", "pr", "main", "nightly")
NIGHTLY_SAMPLE = 5


def all_combinations(config: Config) -> list[Combo]:
    keys = list(config.experiments)
    names = [[v.name for v in config.experiments[k].variants] for k in keys]
    return [dict(zip(keys, values)) for values in itertools.product(*names)]


def baseline(config: Config) -> Combo:
    return {k: CONTROL for k in config.experiments}


def one_at_a_time(config: Config) -> list[Combo]:
    out = []
    for key, exp in config.experiments.items():
        for v in exp.variants:
            if v.name != CONTROL:
                out.append(baseline(config) | {key: v.name})
    return out


def pairwise(config: Config, keys: list[str]) -> list[Combo]:
    """A small set of combinations in which every pair of values of `keys` appears at least once
    (greedy all-pairs). Experiments outside `keys` stay at control."""
    if len(keys) < 2:
        return []
    values = {k: [v.name for v in config.experiments[k].variants] for k in keys}
    uncovered = {((a, va), (b, vb)) for a, b in itertools.combinations(keys, 2)
                 for va in values[a] for vb in values[b]}
    candidates = [dict(zip(keys, vs)) for vs in itertools.product(*(values[k] for k in keys))]

    def pairs(c: Combo) -> set:
        return {((a, c[a]), (b, c[b])) for a, b in itertools.combinations(keys, 2)}

    chosen = []
    while uncovered:
        best = max(candidates, key=lambda c: len(pairs(c) & uncovered))
        chosen.append(baseline(config) | best)
        uncovered -= pairs(best)
    return chosen


def zones(config: Config) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for key, exp in config.experiments.items():
        out.setdefault(exp.zone, []).append(key)
    return out


def tier(name: str, config: Config | None = None, seed: int | None = None) -> list[Combo]:
    if name not in TIERS:
        raise ValueError(f"unknown tier {name!r}; tiers: {TIERS}")
    config = config or load()
    combos = [baseline(config)]
    if name in ("pr", "main", "nightly"):
        combos += one_at_a_time(config)
    if name in ("main", "nightly"):
        for keys in zones(config).values():
            combos += pairwise(config, keys)
    if name == "nightly":
        combos += pairwise(config, list(config.experiments))
        rng = random.Random(seed if seed is not None else nightly_seed())
        combos += rng.sample(all_combinations(config), NIGHTLY_SAMPLE)
    return _unique(combos)


def for_test(combos: list[Combo], config: Config, *, experiment: tuple[str, str] | None = None,
             out_of_bucket: bool = False) -> list[Combo]:
    """The combinations one test runs on, out of a tier.

    * a core-flow test (no marker) runs on all of them: it must work in every bucket;
    * an experiment test, `@pytest.mark.experiment("cta_position", "sticky")`, runs only where that
      variant is on: it checks what the variant is for, so it has nothing to check elsewhere;
    * an out-of-bucket test, `@pytest.mark.out_of_bucket`, runs only with every experiment at
      control: the page most users see.
    """
    if out_of_bucket:
        return [baseline(config)]
    if experiment:
        key, name = experiment
        config.experiments[key].variant(name)  # an unknown experiment or variant is a usage error
        return [c for c in combos if c[key] == name] or [baseline(config) | {key: name}]
    return combos


def nightly_seed() -> int:
    return int(date.today().strftime("%Y%m%d"))


def combo_id(combo: Combo) -> str:
    changed = [f"{k}={v}" for k, v in combo.items() if v != CONTROL]
    return ",".join(changed) or "all-control"


def to_override(combo: Combo) -> str:
    return ",".join(f"{k}:{v}" for k, v in combo.items())


def _unique(combos: list[Combo]) -> list[Combo]:
    seen, out = set(), []
    for c in combos:
        key = tuple(sorted(c.items()))
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Variant combinations per pipeline tier")
    parser.add_argument("--tier", choices=TIERS)
    parser.add_argument("--list", action="store_true", help="list the combinations")
    parser.add_argument("--seed", type=int, help="nightly sample seed (default: today's date)")
    args = parser.parse_args(argv)
    config = load()
    total = len(all_combinations(config))
    print(f"{len(config.experiments)} experiments, {total} possible page versions.")
    print(f"Render contract checks all {total} on every pull request (no browser, under a second).\n")
    for name in ([args.tier] if args.tier else TIERS):
        combos = tier(name, config, args.seed)
        print(f"{name:<8} {len(combos):>3} combinations in the browser")
        if args.list:
            for c in combos:
                print(f"           {combo_id(c)}")
    if not args.tier or args.tier == "nightly":
        print(f"\nnightly sample seed: {args.seed if args.seed is not None else nightly_seed()}")


if __name__ == "__main__":
    main()
