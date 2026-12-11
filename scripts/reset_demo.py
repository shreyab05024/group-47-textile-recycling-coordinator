"""Reset a records file to the two seed batches (T102, T103) before a demo or recording.

Usage:
    python scripts/reset_demo.py                      # uses BATCH_DATA_FILE or data/records.json
    python scripts/reset_demo.py --file /tmp/demo/records.json
    python scripts/reset_demo.py --keep-audit         # keep the old audit log

The old records file and audit log are moved to ``<name>.bak`` files, not deleted, so a reset by
mistake can be undone. Stop the Flask app first: it would otherwise keep serving its old session.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from policy import CompatibilityPolicy  # noqa: E402
from store import BatchStore  # noqa: E402


def reset(records_file: Path, policy_file: Path, keep_audit: bool = False) -> BatchStore:
    """Back up the current files, then let BatchStore write a fresh seeded records file."""
    policy = CompatibilityPolicy.from_file(policy_file)  # check the policy before touching data
    audit_file = records_file.with_suffix(".audit.log")
    backups = [records_file] + ([] if keep_audit else [audit_file])
    for path in backups:
        if path.exists():
            path.replace(path.with_name(path.name + ".bak"))
    return BatchStore(records_file, policy)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    default_file = os.environ.get("BATCH_DATA_FILE", str(ROOT / "data" / "records.json"))
    parser.add_argument("--file", type=Path, default=Path(default_file), help="records file to reset")
    parser.add_argument("--policy", type=Path, default=ROOT / "config" / "compatibility.json")
    parser.add_argument("--keep-audit", action="store_true", help="keep the existing audit log")
    args = parser.parse_args(argv)

    store = reset(args.file, args.policy, args.keep_audit)
    seeded = ", ".join(f"{batch.id} ({batch.classification.label}, {batch.weight_kg:g} kg)" for batch in store.list_batches())
    print(f"Reset {args.file}: {seeded}; no output lots.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
