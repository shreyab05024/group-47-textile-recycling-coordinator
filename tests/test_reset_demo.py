"""scripts/reset_demo.py restores the seed records and keeps a backup."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import reset_demo  # noqa: E402

from models import Status  # noqa: E402
from store import BatchStore  # noqa: E402

POLICY = ROOT / "config" / "compatibility.json"


def test_reset_restores_seed_and_backs_up(tmp_path, policy, capsys):
    records = tmp_path / "records.json"
    store = BatchStore(records, policy)
    store.register("T104", 25, {"cotton": 100})
    store.create_output_lot(["T103", "T104"])
    store.set_disposition("T102", Status.REJECTED, "Contaminated.")

    assert reset_demo.main(["--file", str(records), "--policy", str(POLICY)]) == 0

    fresh = BatchStore(records, policy)
    assert {batch.id: batch.status for batch in fresh.list_batches()} == {
        "T102": Status.AVAILABLE,
        "T103": Status.AVAILABLE,
    }
    assert fresh.overview().lots == {}
    assert fresh.audit_entries() == []
    backup = json.loads((tmp_path / "records.json.bak").read_text(encoding="utf-8"))
    assert "T104" in backup["batches"] and backup["output_lots"]
    assert (tmp_path / "records.audit.log.bak").exists()
    assert "T102" in capsys.readouterr().out


def test_reset_can_keep_the_audit_log(tmp_path, policy):
    records = tmp_path / "new" / "records.json"
    BatchStore(records, policy).register("T104", 25, {"cotton": 100})

    reset_demo.reset(records, POLICY, keep_audit=True)

    assert [entry["action"] for entry in BatchStore(records, policy).audit_entries()] == ["register"]
    assert not (records.parent / "records.audit.log.bak").exists()
