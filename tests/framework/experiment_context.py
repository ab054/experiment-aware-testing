"""Put a browser in a known set of variants, prove the page served them, and record them.

Three rules this enforces:
  1. Tests never rely on random allocation: every experiment is forced through the override
     cookie (the same mechanism QA uses by hand).
  2. Forcing is verified: the page's own `data-experiments` must match what was asked for.
     A mismatch fails as "override not applied" (an environment problem), not as a confusing
     "button not found" twenty lines later.
  3. The assignment is attached to the test result (results JSON, Allure labels, failure
     artifacts), so every failure says which variants it ran in.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import pytest

from app import experiments
from tools.variant_matrix import combo_id, to_override

try:  # Allure is optional locally; CI installs it
    import allure
except ImportError:  # pragma: no cover
    allure = None


class OverrideNotApplied(AssertionError):
    pass


@dataclass(frozen=True)
class ExperimentContext:
    combo: dict[str, str]
    user_id: str

    @classmethod
    def for_test(cls, combo: dict[str, str], nodeid: str) -> "ExperimentContext":
        # A user id unique to this test: carts never collide, and a rerun reuses the same id.
        uid = "qa-" + hashlib.sha256(nodeid.encode()).hexdigest()[:12]
        return cls(dict(combo), uid)

    @property
    def expected_capabilities(self) -> frozenset[str]:
        return experiments.capabilities(self.combo, experiments.load())

    def cookies(self, base_url: str) -> list[dict]:
        return [
            {"name": "uid", "value": self.user_id, "url": base_url},
            {"name": "xp_override", "value": to_override(self.combo), "url": base_url},
        ]

    def verify_served(self, served: dict[str, str]) -> None:
        if served != self.combo:
            diff = {k: (self.combo.get(k), served.get(k)) for k in self.combo if served.get(k) != self.combo.get(k)}
            raise OverrideNotApplied(f"page did not serve the forced variants (wanted, served): {diff}")

    def record(self, node: pytest.Item) -> None:
        node.user_properties.append(("experiments", json.dumps(self.combo, sort_keys=True)))
        if allure:
            allure.dynamic.parameter("variants", combo_id(self.combo))
            for key, value in self.combo.items():
                allure.dynamic.label("experiment", f"{key}={value}")
