"""Sample ratio mismatch (SRM): do the variants get the share of users the config says they should?

    python -m tools.srm cta_position control=40210 top=20110 bottom=19950 sticky=17800
    python -m tools.srm --simulate 100000        # allocation of synthetic users, every experiment

In production this runs on real exposure counts, per experiment, every few hours. A mismatch
means users are being lost or moved somewhere between allocation and the page: a variant that
errors or redirects, a cache serving one version, a bot filter that hits one variant harder.
An experiment with an SRM cannot be analysed, and it is often the first sign a variant is broken
in production, before anyone looks at the metrics.

The test is a chi-square goodness of fit against the configured weights. The usual alarm level
for SRM is p < 0.001: experiments run on many users, so small, real imbalances matter, while a
stricter level than 0.05 keeps false alarms rare across many experiments checked often.
"""
from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass

from app.experiments import Config, allocate, load

ALARM_P = 0.001


def chi2_sf(x: float, df: int) -> float:
    """P(X >= x) for a chi-square distribution: the regularized upper incomplete gamma Q(df/2, x/2)."""
    a, z = df / 2, x / 2
    if z <= 0:
        return 1.0
    log_prefix = -z + a * math.log(z) - math.lgamma(a)
    if z < a + 1:  # series for the lower part, then 1 - P
        term = total = 1 / a
        n = a
        for _ in range(1000):
            n += 1
            term *= z / n
            total += term
            if abs(term) < abs(total) * 1e-15:
                break
        return max(0.0, 1 - total * math.exp(log_prefix))
    tiny = 1e-300  # continued fraction for the upper part (modified Lentz)
    b = z + 1 - a
    c, d = 1 / tiny, 1 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = tiny if abs(d) < tiny else d
        c = b + an / c
        c = tiny if abs(c) < tiny else c
        d = 1 / d
        step = d * c
        h *= step
        if abs(step - 1) < 1e-15:
            break
    return math.exp(log_prefix) * h


@dataclass(frozen=True)
class SrmResult:
    experiment: str
    observed: dict[str, int]
    expected_share: dict[str, float]  # 0..1
    chi2: float
    p_value: float

    @property
    def mismatch(self) -> bool:
        return self.p_value < ALARM_P

    @property
    def total(self) -> int:
        return sum(self.observed.values())


def check(experiment: str, counts: dict[str, int], config: Config | None = None) -> SrmResult:
    config = config or load()
    exp = config.experiments[experiment]
    names = [v.name for v in exp.variants]
    unknown = set(counts) - set(names)
    if unknown:
        raise ValueError(f"{experiment} has no variant(s) {sorted(unknown)}; known: {names}")
    observed = {n: int(counts.get(n, 0)) for n in names}
    total = sum(observed.values())
    if total == 0:
        raise ValueError("no exposures to check")
    share = {v.name: v.weight / 100 for v in exp.variants}
    chi2 = sum((observed[n] - total * share[n]) ** 2 / (total * share[n]) for n in names if share[n] > 0)
    return SrmResult(experiment, observed, share, chi2, chi2_sf(chi2, len(names) - 1))


def simulate(users: int, config: Config | None = None) -> list[SrmResult]:
    """Allocate synthetic users with the real allocation code and check every experiment."""
    config = config or load()
    results = []
    for key, exp in config.experiments.items():
        counts: dict[str, int] = {}
        for i in range(users):
            name = allocate(exp, f"synthetic-{i}", config.salt)
            counts[name] = counts.get(name, 0) + 1
        results.append(check(key, counts, config))
    return results


def render(results: list[SrmResult]) -> str:
    lines = ["| Experiment | Variant | Users | Share | Expected | Verdict |", "|---|---|---|---|---|---|"]
    for r in results:
        verdict = f"**SRM** (p={r.p_value:.2g})" if r.mismatch else f"ok (p={r.p_value:.2g})"
        for i, (name, n) in enumerate(r.observed.items()):
            lines.append(f"| {r.experiment if i == 0 else ''} | {name} | {n} | {100 * n / r.total:.1f}% "
                         f"| {100 * r.expected_share[name]:.1f}% | {verdict if i == 0 else ''} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("experiment", nargs="?")
    parser.add_argument("counts", nargs="*", help="variant=count pairs")
    parser.add_argument("--simulate", type=int, metavar="USERS", help="check allocation of this many synthetic users")
    args = parser.parse_args(argv)
    if args.simulate:
        results = simulate(args.simulate)
    elif args.experiment and args.counts:
        pairs = dict(c.split("=", 1) for c in args.counts)
        results = [check(args.experiment, {k: int(v) for k, v in pairs.items()})]
    else:
        parser.error("give an experiment and variant=count pairs, or --simulate USERS")
    print(render(results))
    bad = [r.experiment for r in results if r.mismatch]
    print(f"\nSample ratio mismatch in: {', '.join(bad)}" if bad else "\nNo sample ratio mismatch.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
