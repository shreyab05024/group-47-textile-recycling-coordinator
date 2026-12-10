# Module interfaces

The base layer (`models.py`, `policy.py`, `store.py`) is the only code that reads or writes the
records file and the only place where fibre rules live. Other modules import these names and
nothing else from it. Owner: Shreya Acharya. Ask before changing a signature here.

## `models.py`

| Name | Kind | Notes |
|---|---|---|
| `Status` | enum | `AVAILABLE`, `ON_HOLD`, `REJECTED`, `CONSUMED`. `.is_final` (CONSUMED, REJECTED), `.label` ("on hold") |
| `Classification` | enum | `COTTON`, `POLYESTER`, `BLEND`, `OTHER`, `UNKNOWN`. `.label` ("cotton") |
| `Batch` | dataclass | `id`, `weight_kg` (intake weight, never changes), `composition` (`{"cotton": 100.0}`; `{}` = declared unknown), `classification`, `status`, `received_at`, `supplier` (or None), `lot_id` (or None), `history` (list of `DispositionEvent`). `.last_reason`, `.available_kg`, `.to_dict()` |
| `OutputLot` | dataclass | `id` (`LOT-001`), `source_batch_ids`, `total_input_weight_kg`, `classification`, `created_at`. `.to_dict()` |
| `DispositionEvent` | dataclass | `status`, `reason` (None for automatic changes), `at` |

## `policy.py`

| Name | Signature | Notes |
|---|---|---|
| `RuleError` | `RuleError(message, field)` | Raised for anything the operator can correct. `field` is `"ids"`, `"weight_kg"`, `"composition"`, `"status"` or `"reason"`. `str(error)` is a complete sentence for the reply |
| `CompatibilityPolicy.from_file` | `(path) -> CompatibilityPolicy` | Reads `config/compatibility.json` |
| `validate_batch_id` | `(batch_id) -> str` | IDs look like `T101` or `LOT-001` (upper case, at least one digit, at most 20 characters) |

Callers normally don't need the policy directly: `BatchStore` applies it on every change.

## `store.py`

Create one store per process:

```python
from policy import CompatibilityPolicy
from store import BatchStore

store = BatchStore("data/records.json", CompatibilityPolicy.from_file("config/compatibility.json"))
```

| Method | Returns | Raises `RuleError` when |
|---|---|---|
| `register(batch_id, weight_kg, composition, supplier=None)` | `Batch` | bad ID, weight or composition; ID already exists |
| `set_disposition(batch_id, status, reason)` | `Batch` | status not ON_HOLD/REJECTED/AVAILABLE; empty reason; batch final; release outside the policy |
| `check_mix(batch_ids)` | `list[Batch]` | fewer than two distinct IDs; a batch not AVAILABLE; different classes; blends beyond tolerance. Writes nothing |
| `create_output_lot(batch_ids)` | `OutputLot` | same checks as `check_mix`, re-run at the moment of creation |
| `trace(lot_id)` | `(OutputLot, list[Batch])` | lot not found |
| `trace_batch(batch_id)` | `(Batch, list[OutputLot])` | batch not found |
| `get_batch(batch_id)` | `Batch` | batch not found |
| `list_batches(status=None)` | `list[Batch]` | never |
| `overview()` | `Records` with `.batches` and `.lots` dicts, and `.to_dict()` for JSON | never |

Every method can also raise `StorageError` when the records file can't be read or written.
Treat that as "nothing was done" and say so.

## Guarantees the other modules can rely on

- A `RuleError` means nothing was written.
- `create_output_lot` saves the lot and marks every source CONSUMED in the same write.
- Every successful change appends one line to the audit log (`records.audit.log`), in the same order as the writes.
- A new records file is seeded with T102 (polyester, 40 kg) and T103 (cotton, 30 kg).
- One process only: the lock does not cover several Flask workers.

## Expected from the other modules

| Module | Provides | Used by |
|---|---|---|
| `interpretation.py` (Sarma) | `interpret(message) -> dict` with `intent`, `ids`, `weight_kg`, `composition`, `supplier`, `status`, `reason`; only fields the operator actually typed | `conversation.py` |
| `conversation.py` (Wali) | `handle(message, session, store, interpreter) -> {"status", "message"}`, where status is one of `success`, `simulated`, `failed`, `pending_approval`, `clarification` | `app.py` |
| `app.py` (Tarun) | `create_app(config) -> Flask`; routes `/chat`, `/records`, `/trace/<id>`, `/health` | browser, tests |
