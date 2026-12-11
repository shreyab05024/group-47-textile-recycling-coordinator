"""Evaluate the interpreter on labelled utterances.

    python eval/run_eval.py                 # rule-based interpreter only
    python eval/run_eval.py --ollama        # also the Ollama model, if the server answers
    python eval/run_eval.py --repeats 20    # more latency repeats

Writes eval/results/nlu_results.json and eval/results/nlu_results.md.
"""
import argparse
import json
import os
import platform
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from interpretation import ACTIONS, OllamaInterpreter, interpret_demo  # noqa: E402

SLOT_CASES = [
    ("Register T101, 100% cotton, 50 kg.", {"weight_kg": 50.0, "composition": {"cotton": 100.0}}),
    ("Register T201 with 80% cotton and 20% polyester, 35 kg", {"weight_kg": 35.0, "composition": {"cotton": 80.0, "polyester": 20.0}}),
    ("add T202, 100% polyester, 12.5 kgs", {"weight_kg": 12.5, "composition": {"polyester": 100.0}}),
    ("record intake T203 100% cotton 8 kilos", {"weight_kg": 8.0, "composition": {"cotton": 100.0}}),
    ("Register T204, 60% cotton, 40% poly, 22 kg", {"weight_kg": 22.0, "composition": {"cotton": 60.0, "polyester": 40.0}}),
    ("Register T104, unknown composition, 10 kg.", {"weight_kg": 10.0, "composition": {}}),
    ("Register T105, 50 kg", {"weight_kg": 50.0, "composition": None}),
    ("Hold T102 because the inspection is incomplete.", {"status": "ON_HOLD", "reason": "the inspection is incomplete"}),
    ("reject T104 because it is contaminated", {"status": "REJECTED", "reason": "it is contaminated"}),
    ("release T102 because inspection passed", {"status": "AVAILABLE", "reason": "inspection passed"}),
    ("List batches on hold", {"status": "ON_HOLD"}),
    ("which batches are available", {"status": "AVAILABLE"}),
    ("Register T206, 100% cotton, 1.5 tonnes", {"weight_kg": 1500.0, "composition": {"cotton": 100.0}}),
]


def load_cases():
    return json.loads((Path(__file__).with_name("utterances.json")).read_text(encoding="utf-8-sig"))


def f1_table(truth, predicted):
    rows = {}
    for intent in ACTIONS:
        tp = sum(1 for t, p in zip(truth, predicted) if t == p == intent)
        fp = sum(1 for t, p in zip(truth, predicted) if p == intent and t != intent)
        fn = sum(1 for t, p in zip(truth, predicted) if t == intent and p != intent)
        support = tp + fn
        if not support and not fp:
            continue
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        rows[intent] = {"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3), "support": support}
    return rows


def run_interpreter(name, interpret, cases, repeats):
    predictions, failures, timings = [], 0, []
    for case in cases:
        samples = []
        action = None
        for _ in range(repeats):
            start = time.perf_counter()
            try:
                action = interpret(case["text"])
            except RuntimeError:
                action = None
            samples.append((time.perf_counter() - start) * 1000)
        timings.append(statistics.median(samples))
        if action is None:
            failures += 1
            action = {"intent": "FAILED", "ids": []}
        predictions.append(action)
    truth = [c["intent"] for c in cases]
    predicted = [p["intent"] for p in predictions]
    correct = sum(t == p for t, p in zip(truth, predicted))
    id_correct = sum(p["ids"] == c["ids"] for c, p in zip(cases, predictions))
    by_group = defaultdict(lambda: [0, 0])
    for c, p in zip(cases, predictions):
        by_group[c["group"]][1] += 1
        by_group[c["group"]][0] += c["intent"] == p["intent"]
    out_of_scope = [(c, p) for c, p in zip(cases, predictions) if c["intent"] == "help"]
    wrong_actions = sum(1 for _, p in out_of_scope if p["intent"] not in {"help", "FAILED"})
    slots_ok = 0
    slot_misses = []
    for text, expected in SLOT_CASES:
        try:
            action = interpret(text)
        except RuntimeError:
            action = {}
        if all(action.get(k) == v for k, v in expected.items()):
            slots_ok += 1
        else:
            slot_misses.append({"text": text, "expected": expected, "got": {k: action.get(k) for k in expected}})
    misses = [{"text": c["text"], "expected": c["intent"], "got": p["intent"]}
              for c, p in zip(cases, predictions) if c["intent"] != p["intent"]]
    ordered = sorted(timings)
    return {
        "interpreter": name, "utterances": len(cases), "repeats": repeats,
        "intent_accuracy": round(correct / len(cases), 3),
        "intent_accuracy_by_group": {g: round(a / n, 3) for g, (a, n) in by_group.items()},
        "macro_f1": round(statistics.mean(v["f1"] for v in f1_table(truth, predicted).values()), 3),
        "per_intent": f1_table(truth, predicted),
        "id_exact_match": round(id_correct / len(cases), 3),
        "slot_accuracy": round(slots_ok / len(SLOT_CASES), 3), "slot_cases": len(SLOT_CASES),
        "out_of_scope_wrongly_acted_on": f"{wrong_actions}/{len(out_of_scope)}",
        "model_failures": failures,
        "latency_ms": {"median": round(statistics.median(timings), 3), "p95": round(ordered[int(0.95 * (len(ordered) - 1))], 3),
                       "max": round(max(timings), 3)},
        "intent_misses": misses, "slot_misses": slot_misses,
    }


def with_fallback(model):
    """The model first, then the rule-based interpreter when the model fails, as the app does."""
    def interpret(text):
        try:
            return model(text)
        except RuntimeError:
            return interpret_demo(text)
    return interpret


def ollama_ready(url):
    from urllib.request import urlopen
    try:
        with urlopen(url.rstrip("/") + "/api/tags", timeout=3):
            return True
    except OSError:
        return False


def markdown(results, environment):
    lines = ["# Interpreter evaluation", "", f"Run on {environment['platform']}, Python {environment['python']}.", ""]
    lines += ["| Interpreter | Utterances | Intent acc. | Macro-F1 | ID exact | Slot acc. | Wrong action on out-of-scope | Median ms | p95 ms |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['interpreter']} | {r['utterances']} | {r['intent_accuracy']} | {r['macro_f1']} | {r['id_exact_match']} | "
                     f"{r['slot_accuracy']} | {r['out_of_scope_wrongly_acted_on']} | {r['latency_ms']['median']} | {r['latency_ms']['p95']} |")
    for r in results:
        lines += ["", f"## {r['interpreter']}: accuracy by group", ""]
        lines += [f"- {g}: {a}" for g, a in r["intent_accuracy_by_group"].items()]
        lines += ["", "Per intent (precision / recall / F1 / support):", ""]
        lines += [f"- {i}: {v['precision']} / {v['recall']} / {v['f1']} / {v['support']}" for i, v in r["per_intent"].items()]
        if r["intent_misses"]:
            lines += ["", "Intent misses:", ""] + [f"- \"{m['text']}\" expected {m['expected']}, got {m['got']}" for m in r["intent_misses"]]
        if r["slot_misses"]:
            lines += ["", "Slot misses:", ""] + [f"- \"{m['text']}\" expected {m['expected']}, got {m['got']}" for m in r["slot_misses"]]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ollama", action="store_true", help="also evaluate the Ollama model")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--tag", default="", help="suffix for the result files, e.g. prayogshala")
    args = parser.parse_args()
    cases = load_cases()
    environment = {"platform": platform.platform(), "python": platform.python_version()}
    results = [run_interpreter("rule-based", interpret_demo, cases, max(args.repeats, 1) * 4)]
    if args.ollama:
        url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
        model = os.environ.get("OLLAMA_MODEL", "qwen3:4b-instruct-2507-q4_K_M")
        if ollama_ready(url):
            try:
                OllamaInterpreter(url, model, 120)("hello")
            except RuntimeError:
                print("Model warm-up failed; continuing.")
            interpreter = OllamaInterpreter(url, model)
            repeats = max(args.repeats // 5, 1)
            results.append(run_interpreter(f"ollama:{model}", interpreter, cases, repeats))
            results.append(run_interpreter(f"ollama+rules fallback:{model}", with_fallback(interpreter), cases, repeats))
        else:
            print(f"Ollama is not answering at {url}; model results skipped.")
    folder = Path(__file__).with_name("results")
    folder.mkdir(exist_ok=True)
    suffix = f"_{args.tag}" if args.tag else ""
    (folder / f"nlu_results{suffix}.json").write_text(json.dumps({"environment": environment, "results": results}, indent=2), encoding="utf-8")
    (folder / f"nlu_results{suffix}.md").write_text(markdown(results, environment), encoding="utf-8")
    for r in results:
        print(f"{r['interpreter']}: intent {r['intent_accuracy']}, macro-F1 {r['macro_f1']}, ids {r['id_exact_match']}, "
              f"slots {r['slot_accuracy']}, out-of-scope acted on {r['out_of_scope_wrongly_acted_on']}, median {r['latency_ms']['median']} ms")
        for m in r["intent_misses"]:
            print("  miss:", m)
        for m in r["slot_misses"]:
            print("  slot miss:", m)


if __name__ == "__main__":
    main()
