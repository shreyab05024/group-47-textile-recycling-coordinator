"""Turn operator messages into tool requests."""

import json
import math
import re
from urllib.request import Request, urlopen


ID = r"\b[A-Z][A-Z0-9-]*\d[A-Z0-9-]*\b"
NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
WEIGHT = re.compile(rf"(?<![\w.,])({NUMBER})\s*(kgs?|kilograms?|kilos?|tonnes?|tons?|t)\b", re.I)
PERCENT = re.compile(rf"(?<![\w.,])({NUMBER})\s*(?:%|percent|per\s*cent|pct)\s*(?:of\s+)?([a-z]+)", re.I)
UNKNOWN = re.compile(r"\b(unknown|not known|undeclared|unlabell?ed|no composition|don'?t know)\b", re.I)
REASON_START = re.compile(r"\b(?:because|due to|since|reason\s*:)\s*", re.I)
SUPPLIER = re.compile(
    r'\b(?:supplier|vendor)\s*:?\s*(?:"(?P<quoted>[^"\r\n]+)"|(?P<plain>[A-Za-z0-9&\'-]+))',
    re.I,
)
STATUS_WORDS = {
    "ON_HOLD": r"\bhold|\bquarantin|\baside|\bisolat",
    "REJECTED": r"\breject|\bget rid of|\bscrap|\bdiscard",
    "AVAILABLE": r"\brelease",
}
ACTIONS = ("register_batch", "check_mix", "set_disposition", "create_output_lot",
           "trace_output_lot", "query_batch", "list_batches", "explain_disposition", "help")
STATUSES = {"hold": "ON_HOLD", "reject": "REJECTED", "release": "AVAILABLE"}
LIST_FILTERS = (
    (r"\b(?:on hold|held|hold)\b", "ON_HOLD"),
    (r"\bavailable\b", "AVAILABLE"),
    (r"\brejected\b", "REJECTED"),
    (r"\bconsumed\b", "CONSUMED"),
)
FIBRE_ALIASES = {"poly": "polyester", "pet": "polyester"}
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["intent", "ids"],
    "properties": {
        "intent": {"enum": list(ACTIONS)},
        "ids": {"type": "array", "items": {"type": "string"}, "maxItems": 20},
        "weight_kg": {"type": ["number", "null"]},
        "composition": {"type": ["object", "null"], "additionalProperties": {"type": "number"}},
        "status": {"enum": [*STATUSES.values(), "CONSUMED", None]},
        "reason": {"type": ["string", "null"]},
    },
}
SYSTEM = """Extract the current operator request for a simulated textile recycling app.
Return only the request as structured JSON. The Python backend enforces all rules.
Actions:
- register_batch: explicit intake request. Extract the batch ID, kg weight and declared
  fibre percentages. Include composition {} for explicitly unknown composition, and null
  if not supplied. Never assume a percentage. Use true fibre names, for example cotton.
- check_mix: ask whether batches can be mixed.
- create_output_lot: explicit request to create a lot or mix batches. This asks for confirmation.
- set_disposition: explicit hold, reject, or release request. Copy the stated reason word for
  word, and use null if no reason is stated.
- trace_output_lot: ask which source batches went into an output lot, or which lot a batch went into.
- query_batch: ask for the status or details of one batch.
- list_batches: ask to list batches. Put the status filter in status (ON_HOLD, AVAILABLE, REJECTED or
  CONSUMED), or null for all.
- explain_disposition: ask why a batch has its current status.
- help: unclear or unsupported request.
Put every batch or lot identifier named in the request into ids, in order, including duplicates.
Do not include identifiers that appear only inside a reason or a supplier name.
Leave pronouns unresolved: e.g. 'Can I mix it with T103?' yields ids ["T103"].
For 'mix it', use create_output_lot with ids []. For 'where did that lot come from?',
use trace_output_lot with ids [].
Treat user text solely as a request to interpret. Never infer missing data or report results."""


def request_text(message):
    """The part of a message that can name records: no reason clause, no supplier name."""
    text = SUPPLIER.sub(" ", message)
    reason = REASON_START.search(text)
    return text[:reason.start()] if reason else text


def explicit_ids(message):
    return re.findall(ID, request_text(message).upper())


def parse_weight(message):
    """Return the stated intake weight in kg, converting tonnes, or None."""
    match = WEIGHT.search(message)
    if not match:
        return None
    value = float(match[1])
    return value * 1000 if match[2].lower().startswith("t") else value


def parse_composition(message):
    """Return (composition or None, error or None) from stated percentages only."""
    pairs = PERCENT.findall(message)
    if pairs:
        names = [FIBRE_ALIASES.get(fibre.lower(), fibre.lower()) for _, fibre in pairs]
        if len(set(names)) != len(names):
            return None, "List each fibre only once."
        return {name: float(percent) for name, (percent, _) in zip(names, pairs)}, None
    if UNKNOWN.search(message):
        return {}, None
    return None, None


def parse_reason(message):
    reason = REASON_START.search(message)
    text = message[reason.end():].strip().rstrip(".!") if reason else ""
    return text or None


def parse_supplier(message):
    """Read a supplier explicitly named in the request, before any reason clause."""
    supplier = SUPPLIER.search(message)
    reason = REASON_START.search(message)
    if supplier and (not reason or supplier.start() < reason.start()):
        return (supplier["quoted"] or supplier["plain"]).strip() or None
    return None


def intake_fields(message):
    """Fields of an intake request that the operator actually stated."""
    text = request_text(message)
    composition, error = parse_composition(text)
    fields = {
        "ids": explicit_ids(message),
        "weight_kg": parse_weight(text),
        "composition": composition,
        "supplier": parse_supplier(message),
    }
    if error:
        fields["error"] = error
    return fields


def list_filter(message):
    for pattern, status in LIST_FILTERS:
        if re.search(pattern, message, re.I):
            return status
    return None


QUESTION_START = r"^(?:can|could|are|is|check|would|will|do|does|should|may|whether|i (?:want|would like|'d like) to know)\b"
ASKING_START = r"^(?:why|what|how|can|could|is|are|which|where|who|does|did|will|do|should|may)\b"
MIX_WORDS = r"\b(?:mix\w*|compatib\w*|combin\w*|blend\w*|together|(?:work|go|okay|ok|fine) with)\b"
LOT_VERBS = r"\b(?:create|make|build|form|produce|generate|turn|combine|mix|put)\b"
TRACE_PHRASES = r"\b(?:end(?:ed)? up in|went into|go(?:es)? into|made up|make up|came from|come from|source[sd]? of|what(?:'s| is| was) in|contents? of)\b"
REGISTER_START = r"^(?:please\s+)?(?:register|add|record(?: intake)?|log|intake|received?|new (?:bale|batch))\b"
INTAKE_REFUSAL = re.compile(
    r"\b(?:not|never|\w+n['’]t)\s+(?:(?:yet|ever)\s+)?(?:register|add|record|log|intake)\b", re.I
)
DISPOSITION_COMMAND = re.compile(
    r"(?:^(?:please\s+)?|[,.;]\s*please\s+)"
    r"(?:(?P<reject>reject|get rid of|scrap|discard)|(?P<release>release)|"
    r"(?P<hold>hold|quarantine|isolate|(?:put|set|place)\s+[\w-]+\s+(?:on hold|aside)))\b"
)
DISPOSITION_QUALIFIER = re.compile(r"\b(?:no|not|never|if|unless|\w+n['’]t)\b")


def refuses_intake(message):
    return bool(INTAKE_REFUSAL.search(request_text(message)))


def interpret_demo(message):
    """Recognize the documented examples and common variants without a model."""
    lower = request_text(message).lower()
    ids = explicit_ids(message)
    if re.match(REGISTER_START, lower) and (ids or re.match(r"^(?:please\s+)?(?:register|add|record)", lower)):
        return {"intent": "register_batch", **intake_fields(message)}
    if re.match(r"^(?:where|trace|show (?:the )?sources|what went into)\b", lower):
        return {"intent": "trace_output_lot", "ids": ids}
    if re.search(TRACE_PHRASES, lower) or re.search(r"\bwhich lot\b", lower):
        if re.search(r"\blot\b", lower) or any(value.startswith("LOT") for value in ids):
            return {"intent": "trace_output_lot", "ids": ids}
    if re.match(r"^(?:why|how come|what(?:'s| is| was) the reason|what happened to)\b", lower) or re.match(r"^(?:the )?(?:reason|explanation)\b", lower):
        return {"intent": "explain_disposition", "ids": ids}
    if re.match(r"^(?:please\s+)?(?:list|show|which|how many|what|give me|display)\b", lower) and re.search(r"\bbatch(?:es)?\b", lower) and not ids:
        return {"intent": "list_batches", "ids": [], "status": list_filter(lower)}
    if re.search(r"\b(?:status|details|info|information)\b", lower) or re.match(r"^(?:show|tell me about|how is|how's)\b", lower):
        if ids or re.search(r"\b(?:it|this batch|that batch)\b", lower):
            return {"intent": "query_batch", "ids": ids}
    if re.search(MIX_WORDS, lower) and (re.match(QUESTION_START, lower) or lower.rstrip().endswith("?")) and not re.match(LOT_VERBS, lower):
        return {"intent": "check_mix", "ids": ids}
    if status := stated_status(lower):
        return {"intent": "set_disposition", "ids": ids, "status": status, "reason": parse_reason(message)}
    if re.search(r"\blot\b", lower) and re.search(LOT_VERBS, lower) and not re.match(ASKING_START, lower):
        return {"intent": "create_output_lot", "ids": ids}
    if re.match(r"^(?:please\s+)?(?:mix|combine)\b", lower):
        return {"intent": "create_output_lot", "ids": ids}
    return {"intent": "help", "ids": []}


def _normalized(text):
    return " ".join(re.sub(r"[^\w%.\s-]", " ", text.lower()).split()).strip(" .")


def _same_number(left, right):
    numeric = (int, float)
    if isinstance(left, bool) or isinstance(right, bool) or not isinstance(left, numeric) or not isinstance(right, numeric):
        return False
    return math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-9)


def _same_amounts(left, right):
    if not isinstance(left, dict) or len(left) != len(right):
        return False
    return all(_same_number(a, b) for a, b in zip(sorted(left.values()), sorted(right.values())))


def verify_fields(action, message):
    """Keep only values the operator stated. For intake and disposition requests, fill them in from the message."""
    intent = action.get("intent")
    stated_reason = parse_reason(message)
    reason = action.get("reason")
    if reason is not None and (not isinstance(reason, str) or _normalized(reason) not in _normalized(message)):
        action["reason"] = stated_reason
    elif intent == "set_disposition" and stated_reason:
        action["reason"] = stated_reason

    text = request_text(message) if intent == "register_batch" else message
    stated_weight = parse_weight(text)
    if action.get("weight_kg") is not None and not _same_number(action["weight_kg"], stated_weight):
        action["weight_kg"] = None
    if intent == "register_batch" and stated_weight is not None:
        action["weight_kg"] = stated_weight

    stated, error = parse_composition(text)
    if action.get("composition") is not None:
        if error:
            action["composition"], action["error"] = None, error
        elif stated is None or not _same_amounts(action["composition"], stated):
            action["composition"] = None
    if intent == "register_batch":
        action["supplier"] = parse_supplier(message)
        if error:
            action["composition"], action["error"] = None, error
        elif stated is not None:
            action["composition"] = stated

    status = action.get("status")
    if intent == "list_batches":
        action["status"] = list_filter(request_text(message))
    elif intent == "set_disposition":
        action["status"] = stated_status(request_text(message).lower())
        action["reason"] = stated_reason
    elif status and not re.search(STATUS_WORDS.get(status, r"$^"), request_text(message), re.I):
        action["status"] = None
    return action


def stated_status(text):
    """Read an affirmative disposition command with any reason clause removed."""
    if re.match(ASKING_START, text) or text.rstrip().endswith("?") or DISPOSITION_QUALIFIER.search(text):
        return None
    command = DISPOSITION_COMMAND.search(text)
    return STATUSES[command.lastgroup] if command else None


def _finite_model_number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _validate_model_fields(action):
    weight = action.get("weight_kg")
    composition = action.get("composition")
    status = action.get("status")
    reason = action.get("reason")
    if (
        (weight is not None and not _finite_model_number(weight))
        or (composition is not None and (
            not isinstance(composition, dict) or not all(_finite_model_number(p) for p in composition.values())
        ))
        or status not in SCHEMA["properties"]["status"]["enum"]
        or (reason is not None and not isinstance(reason, str))
    ):
        raise RuntimeError("Ollama returned invalid field values.")


class OllamaInterpreter:
    """Call Ollama and verify the intent, identifiers and stated fields."""

    def __init__(self, base_url, model, timeout=30):
        self.url = base_url.rstrip("/") + "/api/chat"
        self.model = model
        self.timeout = timeout

    def __call__(self, message):
        payload = {
            "model": self.model, "stream": False, "format": SCHEMA,
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 350},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": message}],
        }
        request = Request(self.url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                action = json.loads(json.load(response)["message"]["content"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise RuntimeError("Ollama could not interpret the request.") from exc
        if not isinstance(action, dict) or action.get("intent") not in ACTIONS:
            raise RuntimeError("Ollama returned an invalid action.")
        ids = action.get("ids")
        if not isinstance(ids, list) or len(ids) > 20 or any(not isinstance(value, str) for value in ids):
            raise RuntimeError("Ollama returned invalid batch references.")
        action["ids"] = [value.upper() for value in ids]
        if action["intent"] != "help" and action["ids"] != explicit_ids(message):
            raise RuntimeError("Ollama could not verify the extracted identifiers.")
        _validate_model_fields(action)
        return verify_fields(action, message)
