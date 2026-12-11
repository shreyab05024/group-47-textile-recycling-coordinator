"""Compatibility policy: validates intake, classifies fibres and decides what can be mixed.

The policy is a synthetic demo policy read from ``config/compatibility.json``. Every rule
violation raises ``RuleError`` naming the field the operator has to correct.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

from models import Batch, Classification, Status

BATCH_ID = re.compile(r"[A-Z][A-Z0-9-]*\d[A-Z0-9-]*")
MAX_ID_LENGTH = 20
MAX_WEIGHT_KG = 100_000
TOTAL_TOLERANCE = 0.01


class RuleError(ValueError):
    """A request the operator can correct.

    ``field`` is ``"ids"``, ``"weight_kg"``, ``"composition"``, ``"status"`` or ``"reason"``,
    so the conversation can keep the other details and ask only for the rejected one.
    """

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.field = field


class PolicyConfigError(ValueError):
    """The policy file is missing a setting or has a value the rules cannot use."""


def _mixable_classes(value) -> frozenset[Classification]:
    if not isinstance(value, list) or not value:
        raise PolicyConfigError("mixable_classes must be a non-empty list of class names.")
    allowed = {Classification.COTTON, Classification.POLYESTER, Classification.BLEND, Classification.OTHER}
    classes = set()
    for name in value:
        try:
            classification = Classification(name)
        except ValueError:
            classification = None
        if classification not in allowed:
            names = ", ".join(sorted(c.value for c in allowed))
            raise PolicyConfigError(f"mixable_classes has {name!r}; use only {names}.")
        classes.add(classification)
    return frozenset(classes)


def _blend_fibres(value) -> frozenset[str]:
    if not isinstance(value, list) or not value:
        raise PolicyConfigError("blend_fibres must be a non-empty list of fibre names.")
    if not all(isinstance(fibre, str) and fibre.strip() for fibre in value):
        raise PolicyConfigError("blend_fibres must contain only non-empty fibre names.")
    return frozenset(fibre.strip().lower() for fibre in value)


def _number(value, key: str, low: float, high: float, whole: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise PolicyConfigError(f"{key} must be a number.")
    if whole and value != int(value):
        raise PolicyConfigError(f"{key} must be a whole number.")
    if not low <= value <= high:
        raise PolicyConfigError(f"{key} must be between {low:g} and {high:g}.")
    return float(value)


def validate_batch_id(batch_id: str) -> str:
    """Return the ID if it looks like T101 or LOT-001; otherwise raise."""
    if not isinstance(batch_id, str) or len(batch_id) > MAX_ID_LENGTH or not BATCH_ID.fullmatch(batch_id):
        raise RuleError("Enter a valid batch ID, such as T101.", "ids")
    return batch_id


def validate_weight(weight_kg) -> float:
    """Return a positive, finite intake weight in kg; otherwise raise."""
    if isinstance(weight_kg, bool) or not isinstance(weight_kg, (int, float)):
        raise RuleError("Enter the intake weight as a number of kg.", "weight_kg")
    if not math.isfinite(weight_kg) or weight_kg <= 0:
        raise RuleError("Enter a finite, positive intake weight in kg.", "weight_kg")
    if weight_kg > MAX_WEIGHT_KG:
        raise RuleError(f"Intake weight must be at most {MAX_WEIGHT_KG:,} kg.", "weight_kg")
    return float(weight_kg)


@dataclass(frozen=True)
class CompatibilityPolicy:
    mixable_classes: frozenset[Classification]
    blend_fibres: frozenset[str]
    blend_tolerance_pct: float
    max_batches_per_lot: int = 20

    @classmethod
    def from_file(cls, path: str | Path) -> "CompatibilityPolicy":
        """Load and check the policy file; a bad file stops start-up with a clear message."""
        try:
            # utf-8-sig accepts a file saved with a byte-order mark.
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise PolicyConfigError(f"Policy file {path} could not be read as JSON.") from exc
        if not isinstance(data, dict):
            raise PolicyConfigError(f"Policy file {path} must contain a JSON object.")
        return cls(
            mixable_classes=_mixable_classes(data.get("mixable_classes")),
            blend_fibres=_blend_fibres(data.get("blend_fibres")),
            blend_tolerance_pct=_number(data.get("blend_tolerance_pct"), "blend_tolerance_pct", 0, 100),
            max_batches_per_lot=int(_number(data.get("max_batches_per_lot", 20), "max_batches_per_lot", 2, 1000, whole=True)),
        )

    # ---------- intake ----------

    def validate_composition(self, composition: dict) -> dict[str, float]:
        """Return the composition with lower-case fibre names. ``{}`` means declared unknown."""
        if not isinstance(composition, dict):
            raise RuleError("Provide fibre names and their percentages.", "composition")
        cleaned: dict[str, float] = {}
        for fibre, percent in composition.items():
            name = str(fibre).strip().lower()
            if not name or isinstance(percent, bool) or not isinstance(percent, (int, float)):
                raise RuleError("Each fibre needs a name and a percentage.", "composition")
            if not math.isfinite(percent) or not 0 < percent <= 100:
                raise RuleError("Each fibre percentage must be greater than 0 and at most 100.", "composition")
            if name in cleaned:
                raise RuleError("List each fibre only once.", "composition")
            cleaned[name] = float(percent)
        if cleaned and abs(sum(cleaned.values()) - 100) > TOTAL_TOLERANCE:
            raise RuleError("Fibre percentages must total 100%. Please check the composition.", "composition")
        return cleaned

    def classify(self, composition: dict[str, float]) -> Classification:
        if not composition:
            return Classification.UNKNOWN
        if len(composition) > 1:
            return Classification.BLEND
        fibre = next(iter(composition))
        return {"cotton": Classification.COTTON, "polyester": Classification.POLYESTER}.get(fibre, Classification.OTHER)

    def hold_reason(self, classification: Classification, composition: dict[str, float]) -> str | None:
        """Why a batch with this composition cannot be mixed, or None if it can."""
        if classification is Classification.UNKNOWN:
            return "Fibre composition is unknown."
        if classification not in self.mixable_classes:
            return f"{classification.label.capitalize()} batches are outside the demo compatibility policy."
        if classification is Classification.BLEND and not set(composition) <= self.blend_fibres:
            fibres = ", ".join(sorted(self.blend_fibres))
            return f"Only blends of {fibres} are covered by the demo compatibility policy."
        return None

    def intake_status(self, composition: dict[str, float]) -> tuple[Classification, Status, str | None]:
        """Classification, starting status and (for held batches) the reason."""
        classification = self.classify(composition)
        reason = self.hold_reason(classification, composition)
        return classification, (Status.ON_HOLD if reason else Status.AVAILABLE), reason

    # ---------- disposition ----------

    def check_release(self, batch: Batch) -> None:
        """Raise unless the batch may return to AVAILABLE."""
        if self.hold_reason(batch.classification, batch.composition):
            raise RuleError(f"Batch {batch.id} is outside the demo compatibility policy and cannot be released.", "status")

    # ---------- mixing ----------

    def check_mix(self, batches: list[Batch]) -> Classification:
        """Return the shared classification if the batches may form one lot; otherwise raise."""
        ids = [batch.id for batch in batches]
        if len(ids) < 2 or len(set(ids)) != len(ids):
            raise RuleError("Provide at least two distinct batch IDs.", "ids")
        if len(ids) > self.max_batches_per_lot:
            raise RuleError(f"Use at most {self.max_batches_per_lot} batches in one lot.", "ids")
        for batch in batches:
            if batch.status is not Status.AVAILABLE:
                raise RuleError(f"Batch {batch.id} is {batch.status.label} and cannot be mixed.", "ids")
        classes = {batch.classification for batch in batches}
        if len(classes) > 1:
            listed = ", ".join(f"{batch.id} ({batch.classification.label})" for batch in batches)
            raise RuleError(f"These batches are incompatible under the demo policy: {listed}.", "ids")
        classification = classes.pop()
        if classification is Classification.BLEND:
            self._check_blend_tolerance(batches)
        return classification

    def _check_blend_tolerance(self, batches: list[Batch]) -> None:
        for left, right in combinations(batches, 2):
            fibres = set(left.composition) | set(right.composition)
            gap = max(abs(left.composition.get(f, 0) - right.composition.get(f, 0)) for f in fibres)
            if gap > self.blend_tolerance_pct:
                raise RuleError(
                    f"Blends {left.id} and {right.id} differ by {gap:g} percentage points; "
                    f"the demo policy allows {self.blend_tolerance_pct:g}.",
                    "ids",
                )
