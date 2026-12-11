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
| `CompatibilityPolicy.from_file` | `(path) -> CompatibilityPolicy` | Reads `config/compatibility.json`; raises `PolicyConfigError` naming the bad setting |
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
| `audit_entries(batch_id=None, limit=None)` | `list[dict]` of `at`, `action`, `ids`, `detail`, oldest first; damaged lines are skipped | never (`ValueError` if `limit` < 1) |

Every method can also raise `StorageError` when the records file can't be read or written.
Treat that as "nothing was done" and say so.

## Guarantees the other modules can rely on

- A `RuleError` means nothing was written.
- `create_output_lot` saves the lot and marks every source CONSUMED in the same write.
- The store attempts to append one line to `records.audit.log` after each committed write, while holding the same lock. An audit-file error is logged and the saved records remain valid.
- A new records file is seeded with T102 (polyester, 40 kg) and T103 (cotton, 30 kg).
- One process only: the lock does not cover several Flask workers.

## Application interfaces

| Module | Interface | Responsibility |
|---|---|---|
| `interpretation.py` | `interpret_demo(message)` or `OllamaInterpreter(...)(message)` | Produces an action with `intent`, `ids`, and applicable fields. Intake can include weight, composition, and a supplier explicitly stated by the operator. |
| `conversation.py` | `confirmation(message, state, store)`, then `execute(message, action, state, store)` for a new intent | Resolves references, preserves partial intake, dispatches store operations, and returns `status` and `message`. |
| `app.py` | `create_app(config)`, `GET /`, `POST /chat`, `POST /chat/clear`, `GET /records`, `GET /trace/<identifier>`, `GET /health` | Validates HTTP input, manages Flask session state, selects the interpreter, and returns JSON to the browser. |

`POST /chat/clear` clears the current dialogue, including pending intake and approvals, and returns
HTTP 204. Saved intake and output lot records stay available.

The `LOT-` prefix is reserved for output lots. If an older intake batch shares an ID with an
output lot, use `?kind=batch` or `?kind=lot` on the trace endpoint, or specify the type in chat
with “Trace batch LOT-001” or “Trace lot LOT-001”. A shared ID by itself selects the output lot.

## Request and data flow

~~~mermaid
flowchart TD
    UI["Operator chat · templates/index.html and static/chat.js"] -->|"POST /chat"| API["Flask · app.py"]
    API -->|"Confirm or Cancel"| Dialogue["Dialogue controller · conversation.py"]
    API -->|"New request"| Interpreter["Rule-based or Ollama · interpretation.py"]
    Interpreter -->|"Structured action"| Dialogue
    API <-->|"Active batch, recent pair, pending intake/lot"| Session["Signed Flask session"]
    Dialogue -->|"Check, read, or request a write"| Store["BatchStore · store.py"]
    Store --> Policy["CompatibilityPolicy · policy.py and config/compatibility.json"]
    Store --> Models["Batch, OutputLot, Status · models.py"]
    Store <-->|"Read and atomically replace"| Records["data/records.json"]
    Store -->|"Append after successful write"| Audit["data/records.audit.log"]
    Store -->|"Result or error"| Dialogue
    Dialogue -->|"Status and message"| API
    API -->|"JSON reply"| UI
    UI -.->|"GET /records, /trace, /health"| API
~~~

A compatible mix is read-only. Creating a lot first returns `pending_approval` and places the source IDs in the session. On confirmation the store checks compatibility again, then atomically saves the simulated lot and marks the sources consumed. A cancelled proposal writes nothing.
