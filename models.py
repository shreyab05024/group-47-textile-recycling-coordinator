"""Data models shared by every module: batches, output lots and their status history."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


def utc_now() -> str:
    """Current time as an ISO-8601 UTC string, to the second."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Status(str, Enum):
    """Where a batch is in its life-cycle. CONSUMED and REJECTED are final."""

    AVAILABLE = "AVAILABLE"
    ON_HOLD = "ON_HOLD"
    REJECTED = "REJECTED"
    CONSUMED = "CONSUMED"

    @property
    def is_final(self) -> bool:
        return self in (Status.CONSUMED, Status.REJECTED)

    @property
    def label(self) -> str:
        """Lower-case words for replies, e.g. 'on hold'."""
        return self.value.replace("_", " ").lower()


class Classification(str, Enum):
    """Fibre class derived from the declared composition."""

    COTTON = "COTTON"
    POLYESTER = "POLYESTER"
    BLEND = "BLEND"
    OTHER = "OTHER"
    UNKNOWN = "UNKNOWN"

    @property
    def label(self) -> str:
        return self.value.lower()


@dataclass
class DispositionEvent:
    """One status change, with the operator's reason (None for automatic changes)."""

    status: Status
    reason: str | None
    at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict:
        return {"status": self.status.value, "reason": self.reason, "at": self.at}

    @classmethod
    def from_dict(cls, data: dict) -> "DispositionEvent":
        return cls(Status(data["status"]), data.get("reason"), data["at"])


@dataclass
class Batch:
    """An intake batch. The intake weight never changes, even after it is consumed."""

    id: str
    weight_kg: float
    composition: dict[str, float]
    classification: Classification
    status: Status
    received_at: str = field(default_factory=utc_now)
    supplier: str | None = None
    lot_id: str | None = None
    history: list[DispositionEvent] = field(default_factory=list)

    def change_status(self, status: Status, reason: str | None) -> None:
        """Set a new status and record it in the history."""
        self.status = status
        self.history.append(DispositionEvent(status, reason))

    @property
    def last_reason(self) -> str | None:
        return self.history[-1].reason if self.history else None

    @property
    def available_kg(self) -> float:
        return self.weight_kg if self.status is Status.AVAILABLE else 0.0

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "weight_kg": self.weight_kg,
            "composition": dict(self.composition),
            "classification": self.classification.value,
            "status": self.status.value,
            "received_at": self.received_at,
            "supplier": self.supplier,
            "lot_id": self.lot_id,
            "history": [event.to_dict() for event in self.history],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Batch":
        return cls(
            id=data["id"],
            weight_kg=float(data["weight_kg"]),
            composition={str(k): float(v) for k, v in data["composition"].items()},
            classification=Classification(data["classification"]),
            status=Status(data["status"]),
            received_at=data["received_at"],
            supplier=data.get("supplier"),
            lot_id=data.get("lot_id"),
            history=[DispositionEvent.from_dict(event) for event in data.get("history", [])],
        )


@dataclass
class OutputLot:
    """A simulated output lot. It records only what went in; nothing is sent to equipment."""

    id: str
    source_batch_ids: list[str]
    total_input_weight_kg: float
    classification: Classification
    created_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source_batch_ids": list(self.source_batch_ids),
            "total_input_weight_kg": self.total_input_weight_kg,
            "classification": self.classification.value,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "OutputLot":
        return cls(
            id=data["id"],
            source_batch_ids=list(data["source_batch_ids"]),
            total_input_weight_kg=float(data["total_input_weight_kg"]),
            classification=Classification(data["classification"]),
            created_at=data["created_at"],
        )
