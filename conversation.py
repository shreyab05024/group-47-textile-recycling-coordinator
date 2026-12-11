"""Session context, tool dispatch, and replies based on actual tool results."""

import re

from interpretation import explicit_ids, intake_fields, refuses_intake
from models import Status
from policy import RuleError


PAIR_REFERENCE = re.compile(r"\b(those two|both|them|these two|that pair|(?:mix|combine)\s+it)\b", re.I)
BATCH_REFERENCE = re.compile(r"\b(it|this batch|that batch)\b", re.I)
CONFIRM_WORDS = {"confirm", "yes", "y", "ok", "okay", "sure", "go ahead", "proceed", "confirm it", "yes please"}
CANCEL_WORDS = {"cancel", "no", "n", "stop", "never mind", "cancel it", "no thanks"}


def reply(status, message):
    return {"status": status, "message": message}


def reference_ids(message, ids, state, *, pair=False):
    """Fill a contextual reference while keeping explicitly named batches."""
    if pair and not ids and PAIR_REFERENCE.search(message):
        return state.get("last_pair", [])
    if BATCH_REFERENCE.search(message) and state.get("active_batch"):
        if (pair and len(ids) == 1) or (not pair and not ids):
            return [state["active_batch"], *ids]
    return ids


def merge_intake(action, prior):
    """Combine this turn's intake fields with those supplied in earlier turns."""
    def pick(name):
        value = action.get(name)
        return value if value not in (None, []) else prior.get(name)
    return {
        "ids": pick("ids") or [],
        "weight_kg": pick("weight_kg"),
        "composition": pick("composition"),
        "supplier": pick("supplier"),
    }


def describe_intake(fields):
    parts = list(fields["ids"])
    if fields["weight_kg"] is not None:
        parts.append(f"{fields['weight_kg']:g} kg")
    if fields["composition"] == {}:
        parts.append("unknown composition")
    elif fields["composition"]:
        parts.append(", ".join(f"{percent:g}% {fibre}" for fibre, percent in fields["composition"].items()))
    if fields["supplier"]:
        parts.append(f"supplier {fields['supplier']}")
    return f"I have {', '.join(parts)}. " if parts else ""


def register(message, action, state, store, prior):
    """Register a batch once every field is known, asking only for what is missing."""
    fields = merge_intake(action, prior)
    if len(fields["ids"]) > 1:
        return reply("clarification", "Please register one batch at a time.")
    missing = [label for name, label in (
        ("ids", "the batch ID"),
        ("weight_kg", "the intake weight in kg"),
        ("composition", "the fibre percentages (or say the composition is unknown)"),
    ) if fields[name] in (None, [])]
    if missing:
        state["pending_intake"] = fields
        return reply("clarification", f"{describe_intake(fields)}Please add {' and '.join(missing)}.")
    try:
        batch = store.register(
            fields["ids"][0], fields["weight_kg"], fields["composition"], supplier=fields["supplier"]
        )
    except RuleError as exc:
        # Keep the valid details so the operator only re-enters the rejected one.
        if exc.field in fields:
            state["pending_intake"] = {**fields, exc.field: [] if exc.field == "ids" else None}
        raise
    state["active_batch"] = batch.id
    status = batch.status.label
    reason = batch.last_reason
    note = f" {reason}" if reason else ""
    return reply("success", f"Batch {batch.id} registered as {batch.classification.label}. "
                 f"Intake weight: {batch.weight_kg:g} kg. Status: {status}.{note}")


def trace_forward(batch_id, state, store):
    """Answer which output lot a batch went into."""
    batch, lots = store.trace_batch(batch_id)
    state["active_batch"] = batch.id
    received = f"{batch.id} ({batch.weight_kg:g} kg received {batch.received_at[:10]})"
    if not lots:
        status = batch.status.label
        return reply("success", f"{received} has not gone into an output lot. Status: {status}.")
    state["last_lot"] = lots[-1].id
    names = ", ".join(f"{lot.id} (simulated, {lot.total_input_weight_kg:g} kg total input)" for lot in lots)
    return reply("success", f"{received} was consumed into {names}.")


def execute(message, action, state, store):
    """Dispatch an interpreted intent and prepare the reply from the tool result."""
    intent = action["intent"]
    prior = state.pop("pending_intake", None)
    if (prior or intent == "register_batch") and refuses_intake(message):
        ids = explicit_ids(message)
        if prior:
            if not ids or not prior["ids"] or ids == prior["ids"]:
                return reply("success", "Batch registration cancelled. Nothing was saved.")
            state["pending_intake"] = prior
            return reply("clarification", f"I still have an unfinished intake for {prior['ids'][0]}.")
        return reply("clarification", "Start with Register when you want to save a batch.")
    intake_follow_up = prior and intent == "help"
    if intake_follow_up:
        # A bare follow-up such as "100% cotton" completes the intake in progress.
        fields = intake_fields(message)
        if fields.get("error") or any(value not in (None, []) for value in fields.values()):
            action, intent = {"intent": "register_batch", **fields}, "register_batch"
    ids = action["ids"]
    if prior and intent == "register_batch" and prior.get("ids") and ids and ids != prior["ids"]:
        if intake_follow_up:
            state["pending_intake"] = prior
            return reply("clarification", f"I have an unfinished intake for {prior['ids'][0]}. "
                         "Continue that intake, or say Register followed by the new batch ID.")
        # An explicit registration for another batch starts a separate intake.
        prior = None
    if action.get("error"):
        if prior:
            state["pending_intake"] = prior
        return reply("failed", action["error"])
    if intent == "help":
        return reply("clarification", "Try registering a batch, checking a mix, putting a batch on hold, asking for a batch status, or tracing an output lot.")
    if intent == "register_batch":
        return register(message, action, state, store, prior or {})
    if intent == "trace_output_lot":
        if not ids and re.search(r"\b(it|that lot|this lot)\b", message, re.I) and state.get("last_lot"):
            ids = [state["last_lot"]]
        if len(ids) != 1:
            return reply("clarification", "Which output lot or batch should I trace? Enter its ID, such as LOT-001 or T101.")
        identifier = ids[0]
        target = re.search(rf"\b(batch|lot)\s+{re.escape(identifier)}\b", message, re.I)
        kind = target[1].lower() if target else store.trace_kind(identifier)
        if kind == "batch":
            return trace_forward(identifier, state, store)
        lot, sources = store.trace(identifier)
        state["last_lot"] = lot.id
        items = ", ".join(f"{source.id} ({source.weight_kg:g} kg received)" for source in sources)
        return reply("success", f"{lot.id} traces back to {items}. "
                     f"Total original input weight: {lot.total_input_weight_kg:g} kg.")
    if intent == "set_disposition":
        ids = reference_ids(message, ids, state)
        if len(ids) != 1 or not action.get("status") or not action.get("reason"):
            return reply("clarification", "Please specify one batch ID, hold/reject/release, and the reason.")
        batch = store.set_disposition(ids[0], Status(action["status"]), action["reason"])
        state["active_batch"] = batch.id
        status = batch.status.label
        return reply("success", f"Batch {batch.id} is now {status}. Reason: {batch.last_reason}")
    if intent == "list_batches":
        status = Status(action["status"]) if action.get("status") else None
        batches = store.list_batches(status)
        label = status.label if status else "registered"
        if not batches:
            return reply("success", f"No {label} batches found.")
        lines = "; ".join(f"{b.id} ({b.classification.label}, {b.weight_kg:g} kg, {b.status.label})" for b in batches)
        return reply("success", f"{len(batches)} {label} batch(es): {lines}.")
    if intent in {"query_batch", "explain_disposition"}:
        ids = reference_ids(message, ids, state)
        if len(ids) != 1:
            return reply("clarification", "Which batch do you mean? Enter one batch ID, such as T101.")
        batch = store.get_batch(ids[0])
        state["active_batch"] = batch.id
        status = batch.status.label
        if intent == "query_batch":
            fibres = ", ".join(f"{p:g}% {n}" for n, p in batch.composition.items()) or "unknown composition"
            return reply("success", f"Batch {batch.id}: {batch.classification.label} ({fibres}), "
                                    f"{batch.weight_kg:g} kg received, status {status}.")
        steps = "; ".join(event.status.label + (f" ({event.reason})" if event.reason else "")
                          for event in batch.history)
        return reply("success", f"Batch {batch.id} is {status}. History: {steps}.")
    ids = reference_ids(message, ids, state, pair=True)
    # A failed or ambiguous mix must not leave an older pair ready for "mix it".
    state.pop("last_pair", None)
    if len(ids) < 2:
        return reply("clarification", "Which batches should I use? Provide at least two distinct batch IDs.")
    if len(ids) > 20:
        return reply("clarification", "Please provide no more than 20 batch IDs per mix.")
    batches = store.check_mix(ids)
    state["last_pair"] = ids
    names = ", ".join(ids)
    if intent == "check_mix":
        fibre = batches[0].classification.label
        return reply("success", f"Mix eligible: {names} are available {fibre} batches.")
    state["pending"] = ids
    return reply("pending_approval", f"Confirm creation of a simulated output lot from {names}? Reply Confirm (or yes) or Cancel (or no).")


def confirmation(message, state, store):
    """Resolve a confirmation or cancellation against the active proposal."""
    normalized = " ".join(message.strip().lower().rstrip(".!").split())
    if normalized in CONFIRM_WORDS:
        answer = "confirm"
    elif normalized in CANCEL_WORDS:
        answer = "cancel"
    else:
        return None
    ids = state.pop("pending", None)
    if not ids:
        if answer == "cancel" and state.pop("pending_intake", None):
            return reply("success", "Batch registration cancelled. Nothing was saved.")
        return reply("clarification", "There is no output lot awaiting confirmation.")
    if answer == "cancel":
        return reply("success", "Output lot creation cancelled.")
    state.pop("last_pair", None)
    lot = store.create_output_lot(ids)
    state["last_lot"] = lot.id
    return reply("simulated", f"Simulated output lot {lot.id} recorded from {', '.join(ids)}. "
                 "Source batches are now consumed, with their original intake weights preserved.")
