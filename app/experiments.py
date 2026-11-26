"""Experiment config and user allocation: who sees which variant.

Allocation is deterministic: the same user always gets the same variant of an experiment,
and each experiment buckets independently (the experiment key is part of the hash), so
being in `top` for one experiment says nothing about another. This is the usual design of
LaunchDarkly / Optimizely style bucketing, reduced to a few lines.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Mapping

import yaml

CONFIG_PATH = Path(__file__).with_name("experiments.yaml")
CONTROL = "control"
BUCKETS = 10_000  # 0.01% resolution


@dataclass(frozen=True)
class Variant:
    name: str
    weight: float
    adds: frozenset[str]
    removes: frozenset[str]


@dataclass(frozen=True)
class Experiment:
    key: str
    zone: str
    enabled: bool
    variants: tuple[Variant, ...]

    def variant(self, name: str) -> Variant:
        for v in self.variants:
            if v.name == name:
                return v
        raise KeyError(f"{self.key} has no variant {name!r}; known: {[v.name for v in self.variants]}")


@dataclass(frozen=True)
class Config:
    salt: str
    required: frozenset[str]
    experiments: dict[str, Experiment]


def parse(raw: Mapping) -> Config:
    experiments = {}
    for key, e in raw["experiments"].items():
        for name in e["variants"]:
            if not isinstance(name, str):
                # YAML 1.1 turns unquoted off / on / no / yes into booleans
                raise ValueError(f"{key}: variant name {name!r} is not a string; quote it in the YAML")
        variants = tuple(
            Variant(name, float(v["weight"]), frozenset(v.get("adds", [])), frozenset(v.get("removes", [])))
            for name, v in e["variants"].items()
        )
        experiments[key] = Experiment(key, e["zone"], bool(e.get("enabled", True)), variants)
    return Config(raw["salt"], frozenset(raw["required"]), experiments)


@lru_cache
def load(path: str = str(CONFIG_PATH)) -> Config:
    return parse(yaml.safe_load(Path(path).read_text()))


def bucket(salt: str, experiment_key: str, user_id: str) -> int:
    """A stable number in [0, BUCKETS) for this user in this experiment."""
    digest = hashlib.sha256(f"{salt}:{experiment_key}:{user_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % BUCKETS


def allocate(experiment: Experiment, user_id: str, salt: str) -> str:
    if not experiment.enabled:
        return CONTROL
    point = bucket(salt, experiment.key, user_id)
    edge = 0.0
    for v in experiment.variants:
        edge += v.weight / 100 * BUCKETS
        if point < edge:
            return v.name
    return experiment.variants[-1].name  # rounding guard: weights that sum to 99.99


class OverrideError(ValueError):
    pass


def parse_overrides(text: str | None, config: Config) -> dict[str, str]:
    """`cta_position:top,price_display:control` -> dict. Unknown keys or variants are an error,
    so a typo in a test fails loudly instead of silently testing the default."""
    if not text:
        return {}
    out = {}
    for part in text.split(","):
        key, sep, name = part.strip().partition(":")
        if not sep or key not in config.experiments:
            raise OverrideError(f"unknown experiment in override: {part!r}")
        try:
            config.experiments[key].variant(name)
        except KeyError as exc:
            raise OverrideError(str(exc)) from exc
        out[key] = name
    return out


def assign(user_id: str, config: Config, overrides: Mapping[str, str] | None = None) -> dict[str, str]:
    """Every experiment's variant for this user. Overrides (QA / tests) win over allocation."""
    overrides = overrides or {}
    return {
        key: overrides.get(key) or allocate(exp, user_id, config.salt)
        for key, exp in config.experiments.items()
    }


def capabilities(assignment: Mapping[str, str], config: Config) -> frozenset[str]:
    """What the page must show for this assignment: the required set, plus what variants add,
    minus what they remove on purpose."""
    caps = set(config.required)
    for key, name in assignment.items():
        v = config.experiments[key].variant(name)
        caps |= v.adds
        caps -= v.removes
    return frozenset(caps)
