"""Persistence and lineage: the only module that reads or writes the records file.

Every change follows the same path: take the lock, read the file, apply the policy, write the
whole file atomically (temporary file, fsync, os.replace), then append one audit line before the
lock is released. A failed rule check raises before anything is written.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from pathlib import Path
from typing import Callable, TypeVar

from models import Batch, OutputLot, Status, utc_now
from policy import CompatibilityPolicy, RuleError, validate_batch_id, validate_weight

T = TypeVar("T")
log = logging.getLogger(__name__)

SEED_BATCHES = [
    ("T102", 40.0, {"polyester": 100.0}),
    ("T103", 30.0, {"cotton": 100.0}),
]
DISPOSITIONS = {Status.ON_HOLD, Status.REJECTED, Status.AVAILABLE}


class StorageError(RuntimeError):
    """The records file is missing, unreadable or not in the expected shape."""


class Records:
    """In-memory view of the records file, used inside one locked operation."""

    def __init__(self, batches: dict[str, Batch], lots: dict[str, OutputLot]):
        self.batches = batches
        self.lots = lots

    def batch(self, batch_id: str) -> Batch:
        if batch_id not in self.batches:
            raise RuleError(f"Batch {batch_id} was not found. Please check the ID.", "ids")
        return self.batches[batch_id]

    def to_dict(self) -> dict:
        return {
            "batches": {key: batch.to_dict() for key, batch in self.batches.items()},
            "output_lots": {key: lot.to_dict() for key, lot in self.lots.items()},
        }


class BatchStore:
    def __init__(self, path: str | Path, policy: CompatibilityPolicy, audit_path: str | Path | None = None):
        self.path = Path(path)
        self.policy = policy
        self.audit_path = Path(audit_path) if audit_path else self.path.with_suffix(".audit.log")
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            if not self.path.exists():
                self._write(self._seed())

    # ---------- reads ----------

    def overview(self) -> Records:
        with self._lock:
            return self._read()

    def get_batch(self, batch_id: str) -> Batch:
        return self.overview().batch(batch_id)

    def list_batches(self, status: Status | None = None) -> list[Batch]:
        batches = self.overview().batches.values()
        return [batch for batch in batches if status is None or batch.status is status]

    def trace_kind(self, identifier: str) -> str:
        """Choose the default trace type, including intake IDs created before LOT- was reserved."""
        if not identifier.startswith("LOT-"):
            return "batch"
        records = self.overview()
        if identifier in records.batches and identifier not in records.lots:
            return "batch"
        return "lot"

    def trace(self, lot_id: str) -> tuple[OutputLot, list[Batch]]:
        """Backward trace: an output lot and the intake batches it consumed."""
        records = self.overview()
        if lot_id not in records.lots:
            raise RuleError(f"Output lot {lot_id} was not found. Please check the ID.", "ids")
        lot = records.lots[lot_id]
        return lot, [records.batch(batch_id) for batch_id in lot.source_batch_ids]

    def trace_batch(self, batch_id: str) -> tuple[Batch, list[OutputLot]]:
        """Forward trace: an intake batch and the output lot(s) it went into."""
        records = self.overview()
        batch = records.batch(batch_id)
        return batch, [lot for lot in records.lots.values() if batch_id in lot.source_batch_ids]

    def check_mix(self, batch_ids: list[str]) -> list[Batch]:
        """Return the batches if they may form one lot; raise RuleError otherwise. Writes nothing."""
        records = self.overview()
        batches = [records.batch(batch_id) for batch_id in batch_ids]
        self.policy.check_mix(batches)
        return batches

    # ---------- changes ----------

    def register(self, batch_id: str, weight_kg: float, composition: dict, supplier: str | None = None) -> Batch:
        batch_id = validate_batch_id(batch_id)
        if batch_id.startswith("LOT-"):
            raise RuleError("The LOT- prefix is reserved for output lots. Choose another batch ID.", "ids")
        weight = validate_weight(weight_kg)
        composition = self.policy.validate_composition(composition)
        supplier = supplier.strip() if isinstance(supplier, str) and supplier.strip() else None

        def change(records: Records) -> Batch:
            if batch_id in records.batches:
                raise RuleError(f"Batch {batch_id} already exists. Use a unique batch ID.", "ids")
            batch = self._new_batch(batch_id, weight, composition, supplier)
            records.batches[batch_id] = batch
            return batch

        return self._change("register", [batch_id], change)

    def set_disposition(self, batch_id: str, status: Status, reason: str) -> Batch:
        if status not in DISPOSITIONS:
            raise RuleError("Choose hold, reject or release.", "status")
        if not isinstance(reason, str) or not reason.strip():
            raise RuleError("Give a reason for this change.", "reason")

        def change(records: Records) -> Batch:
            batch = records.batch(batch_id)
            if batch.status.is_final:
                raise RuleError(f"Batch {batch_id} is {batch.status.label}; that status is final.", "status")
            if status is Status.AVAILABLE:
                self.policy.check_release(batch)
            batch.change_status(status, reason.strip())
            return batch

        return self._change("set_disposition", [batch_id], change, detail=status.value)

    def create_output_lot(self, batch_ids: list[str]) -> OutputLot:
        """Re-check the batches now, then save the lot and consume its sources in one write."""

        def change(records: Records) -> OutputLot:
            batches = [records.batch(batch_id) for batch_id in batch_ids]
            classification = self.policy.check_mix(batches)
            lot_id = f"LOT-{len(records.lots) + 1:03d}"
            lot = OutputLot(lot_id, list(batch_ids), sum(batch.weight_kg for batch in batches), classification)
            for batch in batches:
                batch.lot_id = lot_id
                batch.change_status(Status.CONSUMED, lot_id)
            records.lots[lot_id] = lot
            return lot

        return self._change("create_output_lot", list(batch_ids), change)

    def audit_entries(self, batch_id: str | None = None, limit: int | None = None) -> list[dict]:
        """Audit log entries, oldest first; optionally only those naming ``batch_id``.

        A line that cannot be parsed is skipped with a warning, because the log is a record of
        changes already saved and must not stop the records from being read.
        """
        if limit is not None and limit < 1:
            raise ValueError("limit must be at least 1.")
        try:
            lines = self.audit_path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise StorageError(f"Audit log {self.audit_path} could not be read.") from exc
        entries = []
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                entry = None
            if not isinstance(entry, dict) or not isinstance(entry.get("ids"), list):
                log.warning("Skipping unreadable line %d in audit log %s", number, self.audit_path)
                continue
            if batch_id is None or batch_id in entry["ids"]:
                entries.append(entry)
        return entries[-limit:] if limit else entries

    # ---------- internals ----------

    def _new_batch(self, batch_id: str, weight: float, composition: dict, supplier: str | None) -> Batch:
        classification, status, reason = self.policy.intake_status(composition)
        batch = Batch(batch_id, weight, composition, classification, status, supplier=supplier)
        batch.change_status(status, reason)
        return batch

    def _seed(self) -> Records:
        batches = {bid: self._new_batch(bid, kg, comp, None) for bid, kg, comp in SEED_BATCHES}
        return Records(batches, {})

    def _change(self, action: str, ids: list[str], change: Callable[[Records], T], detail: str | None = None) -> T:
        with self._lock:
            records = self._read()
            result = change(records)  # raises before writing if a rule fails
            self._write(records)
            self._audit(action, ids, detail)  # still inside the lock, so log order = write order
            return result

    def _read(self) -> Records:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise StorageError(f"Records file {self.path} could not be read.") from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("batches"), dict) or not isinstance(raw.get("output_lots"), dict):
            raise StorageError(f"Records file {self.path} is not in the expected shape.")
        try:
            batches = {key: Batch.from_dict(value) for key, value in raw["batches"].items()}
            lots = {key: OutputLot.from_dict(value) for key, value in raw["output_lots"].items()}
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise StorageError(f"Records file {self.path} contains an invalid record.") from exc
        return Records(batches, lots)

    def _write(self, records: Records) -> None:
        handle, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".records-", suffix=".json")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump(records.to_dict(), file, indent=2)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.path)
        except OSError as exc:
            Path(temporary).unlink(missing_ok=True)
            raise StorageError(f"Records file {self.path} could not be written.") from exc

    def _audit(self, action: str, ids: list[str], detail: str | None) -> None:
        # The change is already saved, so a log failure must not turn it into a reported failure.
        line = json.dumps({"at": utc_now(), "action": action, "ids": ids, "detail": detail})
        try:
            with self.audit_path.open("a", encoding="utf-8") as audit_log:
                audit_log.write(line + "\n")
        except OSError:
            log.warning("Audit log %s could not be written for %s %s", self.audit_path, action, ids)
