"""Run the test suite and print a Markdown table of results per test file.

    python scripts/test_table.py                 # print the table
    python scripts/test_table.py --out table.md  # also save it
"""
import argparse
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_tests(report):
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}"]
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True).returncode


def summarize(report):
    totals = OrderedDict()
    for case in ET.parse(report).getroot().iter("testcase"):
        name = case.get("classname", "").split(".")[1] if "." in case.get("classname", "") else case.get("classname", "")
        row = totals.setdefault(name, {"passed": 0, "failed": 0, "skipped": 0})
        if case.find("failure") is not None or case.find("error") is not None:
            row["failed"] += 1
        elif case.find("skipped") is not None:
            row["skipped"] += 1
        else:
            row["passed"] += 1
    return totals


def table(totals):
    lines = ["| Test file | Passed | Failed | Skipped |", "|---|---|---|---|"]
    for name, row in sorted(totals.items()):
        lines.append(f"| {name}.py | {row['passed']} | {row['failed']} | {row['skipped']} |")
    total = {key: sum(row[key] for row in totals.values()) for key in ("passed", "failed", "skipped")}
    lines.append(f"| **Total** | {total['passed']} | {total['failed']} | {total['skipped']} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", help="also write the table to this file")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        report = Path(folder) / "report.xml"
        code = run_tests(report)
        if not report.exists():
            print("pytest did not produce a report.")
            return code or 1
        text = table(summarize(report))
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
