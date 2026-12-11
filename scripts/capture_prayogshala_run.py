"""Record actual HTTP replies from a disposable Phase I demo instance."""

import argparse
import json
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import HTTPCookieProcessor, Request, build_opener

SCENARIOS = [
    ("S1 · Register and classify", [
        ('Register T101, 50 kg, supplier "Demo Mill P808".', "clarification", "fibre percentages"),
        ("100% cotton", "success", "registered as cotton"),
    ]),
    ("S2 · Block an incompatible mix", [
        ("Can I mix T101 with T102?", "failed", "incompatible"),
    ]),
    ("S3 · Use context and approve a simulated lot", [
        ("Can I mix it with T103?", "success", "T101, T103"),
        ("Create an output lot from those two.", "pending_approval", "T101, T103"),
        ("Confirm", "simulated", "LOT-001"),
    ]),
    ("S4 · Hold, explain, and release", [
        ("Hold T102 because the label is torn.", "success", "on hold"),
        ("Why is T102 on hold?", "success", "label is torn"),
        ("Release T102 because the label was replaced.", "success", "available"),
    ]),
    ("S5 · Trace a lot and its sources", [
        ("Where did that lot come from?", "success", "80 kg"),
        ("Trace T101", "success", "LOT-001"),
    ]),
    ("N1 · Reject an invalid weight", [
        ("Register T110, 100% cotton, -10 kg.", "failed", "positive intake weight"),
        ("100% cotton, 10 kg", "success", "registered as cotton"),
    ]),
    ("N2 · Reject an unknown batch", [
        ("Can I mix T102 with T999?", "failed", "T999 was not found"),
    ]),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:5179", help="Flask URL, with fresh synthetic data")
    parser.add_argument("--out", type=Path, required=True, help="Path for the transcript Markdown")
    args = parser.parse_args()
    base_url = args.url.rstrip("/")
    opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def call(path, message=None):
        request = Request(base_url + path)
        if message is not None:
            request.data = json.dumps({"message": message}).encode()
            request.add_header("Content-Type", "application/json")
        with opener.open(request, timeout=35) as response:
            return json.load(response)

    health = call("/health")
    if health["status"] != "ok":
        raise SystemExit(f"Unhealthy instance: {health}")
    before = call("/records")
    seed_status = {batch["id"]: batch["status"] for batch in before["batches"]}
    if seed_status != {"T102": "AVAILABLE", "T103": "AVAILABLE"} or before["output_lots"]:
        raise SystemExit("Use a fresh demo data file. This runner writes synthetic records.")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lines = ["# Phase I live HTTP transcript", "", f"- Run time (UTC): {now}",
             f"- Interpreter: {health['interpreter']}", f"- Storage: {health['storage']}", ""]
    for name, turns in SCENARIOS:
        lines.extend([f"## {name}", ""])
        for message, status, fragment in turns:
            result = call("/chat", message)
            lines.extend([f"- Operator: {message}", f"- Assistant [{result['status']}]: {result['message']}", ""])
            if result["status"] != status or fragment not in result["message"]:
                raise SystemExit(f"Unexpected response to {message!r}: {result}")
            if status == "pending_approval" and call("/records")["output_lots"]:
                raise SystemExit("A lot was saved before confirmation.")
        print(f"PASS {name}")

    after = call("/records")
    batches = {batch["id"]: batch for batch in after["batches"]}
    if batches["T101"]["supplier"] != "Demo Mill P808" or len(after["output_lots"]) != 1:
        raise SystemExit("Final records do not contain the expected supplier and single simulated lot.")
    lines.append("Verified the persisted supplier and simulated lot through the records API.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Transcript saved to {args.out}")


if __name__ == "__main__":
    main()
