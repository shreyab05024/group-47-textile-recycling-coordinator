"""B4: persistence, lots, traceability and failure handling."""

import json
import threading

import pytest

from models import Status
from policy import RuleError
from store import BatchStore, StorageError


def test_seed_batches(store):
    assert {batch.id for batch in store.list_batches()} == {"T102", "T103"}
    assert store.get_batch("T102").status is Status.AVAILABLE


def test_register_with_supplier_and_held_intake(store):
    batch = store.register("T101", 50, {"Cotton": 100}, supplier=" GreenLoop ")
    assert (batch.classification.value, batch.status, batch.supplier) == ("COTTON", Status.AVAILABLE, "GreenLoop")
    held = store.register("T104", 10, {})
    assert held.status is Status.ON_HOLD and held.last_reason == "Fibre composition is unknown."


def test_rejected_input_writes_nothing(store):
    before = store.path.read_bytes()
    for args, field in [
        (("T101", 50, {"cotton": 60}), "composition"),
        (("T101", -1, {"cotton": 100}), "weight_kg"),
        (("T102", 5, {"cotton": 100}), "ids"),
    ]:
        with pytest.raises(RuleError) as caught:
            store.register(*args)
        assert caught.value.field == field
    assert store.path.read_bytes() == before


def test_lot_consumes_sources_in_one_write_and_traces_both_ways(store):
    store.register("T101", 50, {"cotton": 100}, supplier="GreenLoop")
    lot = store.create_output_lot(["T101", "T103"])
    assert (lot.id, lot.total_input_weight_kg) == ("LOT-001", 80)
    saved = json.loads(store.path.read_text())
    assert saved["batches"]["T101"]["status"] == "CONSUMED"
    assert saved["batches"]["T101"]["weight_kg"] == 50  # intake weight kept
    traced_lot, sources = store.trace("LOT-001")
    assert [s.id for s in sources] == ["T101", "T103"] and sources[0].supplier == "GreenLoop"
    batch, lots = store.trace_batch("T101")
    assert batch.lot_id == "LOT-001" and [l.id for l in lots] == ["LOT-001"]


def test_trace_survives_a_restart(store, policy):
    store.register("T101", 50, {"cotton": 100})
    store.create_output_lot(["T101", "T103"])
    reopened = BatchStore(store.path, policy)
    assert [b.id for b in reopened.trace("LOT-001")[1]] == ["T101", "T103"]
    with pytest.raises(RuleError, match="consumed"):
        reopened.create_output_lot(["T101", "T103"])


def test_incompatible_or_held_lot_writes_nothing(store):
    before = store.path.read_bytes()
    with pytest.raises(RuleError, match="incompatible"):
        store.create_output_lot(["T102", "T103"])
    store.set_disposition("T103", Status.ON_HOLD, "inspection pending")
    store.register("T101", 50, {"cotton": 100})
    after_setup = store.path.read_bytes()
    with pytest.raises(RuleError, match="on hold"):
        store.create_output_lot(["T101", "T103"])
    assert store.path.read_bytes() == after_setup != before
    assert store.overview().lots == {}


def test_disposition_rules(store):
    with pytest.raises(RuleError) as caught:
        store.set_disposition("T102", Status.ON_HOLD, "  ")
    assert caught.value.field == "reason"
    store.set_disposition("T102", Status.ON_HOLD, "inspection pending")
    store.set_disposition("T102", Status.AVAILABLE, "inspection passed")
    assert [e.status for e in store.get_batch("T102").history] == [Status.AVAILABLE, Status.ON_HOLD, Status.AVAILABLE]
    store.register("T105", 15, {"wool": 100})
    with pytest.raises(RuleError, match="cannot be released"):
        store.set_disposition("T105", Status.AVAILABLE, "looks fine")
    store.set_disposition("T105", Status.REJECTED, "contaminated")
    with pytest.raises(RuleError, match="final"):
        store.set_disposition("T105", Status.ON_HOLD, "again")
    with pytest.raises(RuleError):
        store.set_disposition("T102", Status.CONSUMED, "manual")


def test_unknown_ids(store):
    with pytest.raises(RuleError, match="T999 was not found"):
        store.trace_batch("T999")
    with pytest.raises(RuleError, match="LOT-009 was not found"):
        store.trace("LOT-009")


@pytest.mark.parametrize("content", ["{not json", "[]", '{"batches": {}}', '{"batches": {"T1": {}}, "output_lots": {}}'])
def test_damaged_file_raises_storage_error(store, content):
    store.path.write_text(content)
    with pytest.raises(StorageError):
        store.list_batches()


def test_audit_log_order_matches_writes(store):
    def register(n):
        store.register(f"T{200 + n}", 10, {"cotton": 100})

    threads = [threading.Thread(target=register, args=(n,)) for n in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    logged = [json.loads(line)["ids"][0] for line in store.audit_path.read_text().splitlines()]
    saved = list(json.loads(store.path.read_text())["batches"])[2:]  # insertion order, after the seed
    assert logged == saved and len(logged) == 10


def test_audit_failure_does_not_undo_a_saved_change(store, caplog):
    store.audit_path.mkdir()  # a directory cannot be opened for appending
    batch = store.register("T101", 50, {"cotton": 100})
    assert store.get_batch("T101") == batch
    assert "Audit log" in caplog.text


# ---------- audit log reader ----------


def test_audit_entries_follow_changes_in_order(store):
    assert store.audit_entries() == []
    store.register("T104", 25, {"cotton": 100})
    store.set_disposition("T102", Status.ON_HOLD, "Label is torn.")
    store.create_output_lot(["T103", "T104"])

    entries = store.audit_entries()
    assert [entry["action"] for entry in entries] == ["register", "set_disposition", "create_output_lot"]
    assert entries[1]["detail"] == "ON_HOLD"
    assert [entry["action"] for entry in store.audit_entries("T104")] == ["register", "create_output_lot"]
    assert store.audit_entries("T999") == []
    assert [entry["action"] for entry in store.audit_entries(limit=1)] == ["create_output_lot"]


def test_rejected_change_is_not_audited(store):
    with pytest.raises(RuleError):
        store.create_output_lot(["T102", "T103"])  # polyester and cotton cannot mix
    assert store.audit_entries() == []


def test_audit_reader_skips_damaged_lines(store, caplog):
    store.register("T104", 25, {"cotton": 100})
    with store.audit_path.open("a", encoding="utf-8") as audit_log:
        audit_log.write("not json\n\n" + json.dumps({"action": "x"}) + "\n")
    store.set_disposition("T104", Status.REJECTED, "Wet bale.")

    assert [entry["action"] for entry in store.audit_entries()] == ["register", "set_disposition"]
    assert "Skipping unreadable line" in caplog.text


def test_audit_reader_rejects_bad_limit(store):
    with pytest.raises(ValueError):
        store.audit_entries(limit=0)
