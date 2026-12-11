"""Failure injection: broken storage, failed writes and an unavailable model.

In every case the app must not crash and must not report success for something that did not happen.
"""
import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app import create_app
from policy import CompatibilityPolicy
from store import BatchStore


@pytest.fixture
def records_path(tmp_path):
    return tmp_path / "records.json"


@pytest.fixture
def config(records_path):
    return {"TESTING": True, "INTERPRETER": "demo", "BATCH_DATA_FILE": records_path}


@pytest.fixture
def client(config):
    return create_app(config).test_client()


def say(client, message, expect_status):
    result = client.post("/chat", json={"message": message}).get_json()
    assert result["status"] == expect_status, result
    return result["message"]


def test_damaged_record_file_is_reported_and_left_alone(client, records_path):
    records_path.write_text("{this is not json")
    text = say(client, "Register T101, 100% cotton, 50 kg.", "failed")
    assert "could not be read" in text
    assert records_path.read_text() == "{this is not json"


def test_failed_write_does_not_claim_registration(client):
    with patch("store.os.replace", side_effect=OSError("disk full")):
        text = say(client, "Register T101, 100% cotton, 50 kg.", "failed")
    assert "could not be written" in text
    assert "T101" not in [batch["id"] for batch in client.get("/records").get_json()["batches"]]


def test_failed_lot_write_keeps_sources_available(client):
    say(client, "Register T101, 100% cotton, 50 kg.", "success")
    say(client, "Create an output lot from T101 and T103.", "pending_approval")
    with patch("store.os.replace", side_effect=OSError("disk full")):
        say(client, "Confirm", "failed")
    records = client.get("/records").get_json()
    assert records["output_lots"] == []
    assert all(batch["status"] == "AVAILABLE" for batch in records["batches"])


def test_record_file_deleted_while_running(client, records_path):
    records_path.unlink()
    say(client, "What is the status of T102?", "failed")
    assert client.get("/health").get_json()["storage"] == "unavailable"


def test_model_down_falls_back_and_says_so(config):
    client = create_app({**config, "INTERPRETER": "ollama"}).test_client()
    with patch("interpretation.urlopen", side_effect=OSError("connection refused")):
        result = client.post("/chat", json={"message": "Can I mix T102 and T103?"}).get_json()
    assert (result["interpreter"], result["status"]) == ("fallback", "failed")


@pytest.mark.parametrize("content", [
    "not json at all",
    json.dumps({"intent": "check_mix", "ids": ["T999", "T103"]}),
    json.dumps({"intent": "delete_everything", "ids": []}),
])
def test_model_returns_garbage_or_invented_ids(config, content):
    client = create_app({**config, "INTERPRETER": "ollama"}).test_client()
    reply = io.BytesIO(json.dumps({"message": {"content": content}}).encode())
    with patch("interpretation.urlopen", return_value=reply):
        result = client.post("/chat", json={"message": "Can I mix T102 and T103?"}).get_json()
    assert result["interpreter"] == "fallback"


@pytest.mark.parametrize("fields", [
    {"status": ["ON_HOLD"]},
    {"reason": {"text": "the label is torn"}},
    {"weight_kg": "5"},
    {"weight_kg": 10**400},
    {"composition": {"cotton": 60, "polyester": "40"}},
])
def test_invalid_optional_model_fields_fall_back_to_operator_text(config, fields):
    client = create_app({**config, "INTERPRETER": "ollama"}).test_client()
    content = json.dumps({"intent": "set_disposition", "ids": ["T102"], **fields})
    response = io.BytesIO(json.dumps({"message": {"content": content}}).encode())
    with patch("interpretation.urlopen", return_value=response):
        result = client.post("/chat", json={"message": "Hold T102 because the label is torn."}).get_json()
    assert (result["interpreter"], result["status"]) == ("fallback", "success")
    batch = client.get("/trace/T102").get_json()["batch"]
    assert batch["status"] == "ON_HOLD"


def test_model_answer_is_used_when_valid(config):
    client = create_app({**config, "INTERPRETER": "ollama"}).test_client()
    content = json.dumps({"intent": "query_batch", "ids": ["T102"]})
    reply = io.BytesIO(json.dumps({"message": {"content": content}}).encode())
    with patch("interpretation.urlopen", return_value=reply):
        result = client.post("/chat", json={"message": "What is the status of T102?"}).get_json()
    assert (result["interpreter"], result["status"]) == ("ollama", "success")


def test_audit_log_failure_does_not_undo_a_saved_change(records_path):
    policy = CompatibilityPolicy.from_file(Path(__file__).resolve().parents[1] / "config" / "compatibility.json")
    store = BatchStore(records_path, policy, audit_path=records_path.parent)
    store.register("T201", 10, {"cotton": 100})
    assert "T201" in store.overview().batches
