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


@pytest.fixture
def chat_client(tmp_path):
    from app import create_app

    return create_app({
        "TESTING": True,
        "INTERPRETER": "demo",
        "BATCH_DATA_FILE": tmp_path / "records.json",
    }).test_client()


@pytest.fixture
def say(chat_client):
    def send(message, status="success"):
        response = chat_client.post("/chat", json={"message": message})
        result = response.get_json()
        assert response.status_code == 200 and result["status"] == status, result
        return result["message"]

    return send
