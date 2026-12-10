"""B2: data models round-trip through JSON without losing anything."""

import json

from models import Batch, Classification, DispositionEvent, OutputLot, Status


def make_batch():
    batch = Batch("T101", 50.0, {"cotton": 100.0}, Classification.COTTON, Status.AVAILABLE, supplier="GreenLoop")
    batch.change_status(Status.AVAILABLE, None)
    batch.change_status(Status.ON_HOLD, "inspection pending")
    return batch


def test_batch_round_trip():
    batch = make_batch()
    restored = Batch.from_dict(json.loads(json.dumps(batch.to_dict())))
    assert restored == batch
    assert restored.supplier == "GreenLoop"
    assert [event.status for event in restored.history] == [Status.AVAILABLE, Status.ON_HOLD]


def test_lot_round_trip():
    lot = OutputLot("LOT-001", ["T101", "T103"], 80.0, Classification.COTTON)
    assert OutputLot.from_dict(json.loads(json.dumps(lot.to_dict()))) == lot


def test_status_helpers():
    assert Status.CONSUMED.is_final and Status.REJECTED.is_final
    assert not Status.ON_HOLD.is_final
    assert Status.ON_HOLD.label == "on hold"
    assert Classification.BLEND.label == "blend"


def test_change_status_records_history_and_available_weight():
    batch = make_batch()
    assert batch.last_reason == "inspection pending"
    assert batch.available_kg == 0
    batch.change_status(Status.AVAILABLE, "inspection passed")
    assert batch.available_kg == 50
    assert isinstance(batch.history[-1], DispositionEvent)
