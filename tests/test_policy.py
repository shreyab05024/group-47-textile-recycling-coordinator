"""B3: intake validation, classification and mixing rules."""

import json

import pytest

from models import Batch, Classification, Status
from policy import CompatibilityPolicy, PolicyConfigError, RuleError, validate_batch_id, validate_weight


def batch(batch_id, composition, policy, status=None):
    classification, start, _ = policy.intake_status(composition)
    return Batch(batch_id, 10.0, composition, classification, status or start)


def field_of(call, *args):
    with pytest.raises(RuleError) as caught:
        call(*args)
    return caught.value.field


@pytest.mark.parametrize("composition, classification, status", [
    ({"cotton": 100}, Classification.COTTON, Status.AVAILABLE),
    ({"polyester": 100}, Classification.POLYESTER, Status.AVAILABLE),
    ({"cotton": 65, "polyester": 35}, Classification.BLEND, Status.AVAILABLE),
    ({"cotton": 70, "elastane": 30}, Classification.BLEND, Status.ON_HOLD),
    ({"wool": 100}, Classification.OTHER, Status.ON_HOLD),
    ({}, Classification.UNKNOWN, Status.ON_HOLD),
])
def test_classification_and_starting_status(policy, composition, classification, status):
    got_class, got_status, reason = policy.intake_status(composition)
    assert (got_class, got_status) == (classification, status)
    assert (reason is None) == (status is Status.AVAILABLE)


@pytest.mark.parametrize("composition, message", [
    ({"cotton": 60}, "total 100%"),
    ({"cotton": -100}, "greater than 0"),
    ({"cotton": 50, "Cotton": 50}, "only once"),
    ({"": 100}, "name"),
    ({"cotton": float("nan")}, "greater than 0"),
    ("cotton", "fibre names"),
])
def test_invalid_compositions_name_the_field(policy, composition, message):
    with pytest.raises(RuleError) as caught:
        policy.validate_composition(composition)
    assert message in str(caught.value)
    assert caught.value.field == "composition"


def test_ids_and_weights(policy):
    assert validate_batch_id("T101") == "T101"
    assert validate_batch_id("LOT-001") == "LOT-001"
    for bad in ["t101", "T", "101", "T" + "1" * 25, None]:
        assert field_of(validate_batch_id, bad) == "ids"
    assert validate_weight(50) == 50.0
    for bad in [0, -5, float("inf"), "50", True, 200_000]:
        assert field_of(validate_weight, bad) == "weight_kg"


def test_mix_rules(policy):
    cotton_a, cotton_b = batch("T1", {"cotton": 100}, policy), batch("T2", {"cotton": 100}, policy)
    poly = batch("T3", {"polyester": 100}, policy)
    assert policy.check_mix([cotton_a, cotton_b]) is Classification.COTTON
    with pytest.raises(RuleError, match="incompatible"):
        policy.check_mix([cotton_a, poly])
    with pytest.raises(RuleError, match="at least two distinct"):
        policy.check_mix([cotton_a, cotton_a])
    held = batch("T4", {"cotton": 100}, policy, Status.ON_HOLD)
    with pytest.raises(RuleError, match="on hold"):
        policy.check_mix([cotton_a, held])


def test_blend_tolerance(policy):
    a = batch("T1", {"cotton": 65, "polyester": 35}, policy)
    near = batch("T2", {"cotton": 60, "polyester": 40}, policy)
    far = batch("T3", {"cotton": 40, "polyester": 60}, policy)
    assert policy.check_mix([a, near]) is Classification.BLEND
    with pytest.raises(RuleError, match="differ by 25"):
        policy.check_mix([a, far])


def test_release_rules(policy):
    policy.check_release(batch("T1", {"cotton": 100}, policy, Status.ON_HOLD))
    with pytest.raises(RuleError, match="cannot be released"):
        policy.check_release(batch("T2", {"wool": 100}, policy))


def test_policy_file_with_byte_order_mark(tmp_path):
    path = tmp_path / "policy.json"
    data = {"mixable_classes": ["COTTON"], "blend_fibres": ["cotton"], "blend_tolerance_pct": 5}
    path.write_text("﻿" + json.dumps(data), encoding="utf-8")
    loaded = CompatibilityPolicy.from_file(path)
    assert loaded.mixable_classes == {Classification.COTTON}
    assert loaded.max_batches_per_lot == 20


# ---------- policy file checks ----------

GOOD_CONFIG = {
    "mixable_classes": ["COTTON", "POLYESTER", "BLEND"],
    "blend_fibres": ["cotton", "polyester"],
    "blend_tolerance_pct": 10,
    "max_batches_per_lot": 20,
}


def _load(tmp_path, **changes):
    config = {**GOOD_CONFIG, **changes}
    config = {key: value for key, value in config.items() if value is not None}
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return CompatibilityPolicy.from_file(path)


def test_good_config_loads(tmp_path):
    policy = _load(tmp_path, max_batches_per_lot=None)
    assert policy.max_batches_per_lot == 20
    assert policy.blend_fibres == frozenset({"cotton", "polyester"})


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"mixable_classes": ["COTTON", "WOOL"]}, "mixable_classes"),
        ({"mixable_classes": ["UNKNOWN"]}, "mixable_classes"),
        ({"mixable_classes": []}, "mixable_classes"),
        ({"blend_fibres": []}, "blend_fibres"),
        ({"blend_fibres": ["cotton", ""]}, "blend_fibres"),
        ({"blend_tolerance_pct": -1}, "blend_tolerance_pct"),
        ({"blend_tolerance_pct": "10"}, "blend_tolerance_pct"),
        ({"blend_tolerance_pct": None}, "blend_tolerance_pct"),
        ({"max_batches_per_lot": 1}, "max_batches_per_lot"),
        ({"max_batches_per_lot": 2.5}, "max_batches_per_lot"),
        ({"max_batches_per_lot": True}, "max_batches_per_lot"),
    ],
)
def test_bad_config_is_rejected(tmp_path, changes, message):
    with pytest.raises(PolicyConfigError, match=message):
        _load(tmp_path, **changes)


def test_unreadable_config_is_rejected(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(PolicyConfigError, match="could not be read"):
        CompatibilityPolicy.from_file(path)
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(PolicyConfigError, match="JSON object"):
        CompatibilityPolicy.from_file(path)
    with pytest.raises(PolicyConfigError, match="could not be read"):
        CompatibilityPolicy.from_file(tmp_path / "missing.json")
