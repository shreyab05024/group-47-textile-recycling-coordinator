import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from policy import CompatibilityPolicy  # noqa: E402
from store import BatchStore  # noqa: E402


@pytest.fixture
def policy():
    return CompatibilityPolicy.from_file(ROOT / "config" / "compatibility.json")


@pytest.fixture
def store(tmp_path, policy):
    return BatchStore(tmp_path / "records.json", policy)
