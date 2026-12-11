"""Exercise the dialogue state across real Flask chat requests."""

import io
import json
from unittest.mock import patch

import pytest

from app import create_app


def test_disposition_words_in_the_reason_do_not_change_the_command(say, chat_client):
    assert "on hold" in say("Put T102 aside because the label says reject.")
    records = chat_client.get("/records").get_json()
    batch = next(batch for batch in records["batches"] if batch["id"] == "T102")
    assert batch["status"] == "ON_HOLD"
    assert batch["history"][-1]["reason"] == "the label says reject"


@pytest.mark.parametrize("message", [
    "Don't release T102 because the label is still torn.",
    "Please don’t release T102 because the label is still torn.",
    "Should I release T102 because a new label arrived?",
    "Release T102 if a new label arrives.",
    "T102 was released because the label was replaced.",
])
@pytest.mark.parametrize("mode", ["demo", "ollama"])
def test_non_commands_do_not_release_a_held_batch(tmp_path, message, mode):
    app = create_app({"TESTING": True, "INTERPRETER": mode, "BATCH_DATA_FILE": tmp_path / "records.json"})
    client = app.test_client()

    def send(text):
        action = {"intent": "set_disposition", "ids": ["T102"]}
        response = io.BytesIO(json.dumps({"message": {"content": json.dumps(action)}}).encode())
        with patch("interpretation.urlopen", return_value=response):
            return client.post("/chat", json={"message": text}).get_json()

    assert send("Hold T102 because the label is torn.")["status"] == "success"
    before = client.get("/records").get_json()
    assert send(message)["status"] == "clarification"
    assert client.get("/records").get_json() == before
    assert send("Release T102 because the label was replaced.")["status"] == "success"


def test_missing_composition_retains_id_weight_and_supplier(say, chat_client):
    text = say('Register T101, 50 kg, supplier "Mill P808".', "clarification")
    assert "I have T101, 50 kg, supplier Mill P808" in text
    assert "fibre percentages" in text
    assert "registered as cotton" in say("100% cotton")
    records = chat_client.get("/records").get_json()
    batch = next(batch for batch in records["batches"] if batch["id"] == "T101")
    assert (batch["weight_kg"], batch["supplier"]) == (50, "Mill P808")


@pytest.mark.parametrize(("query", "status"), [
    ("What is the status of T102?", "success"),
    ("What is the status of T999?", "failed"),
])
def test_unfinished_intake_survives_an_unrelated_status_query(say, chat_client, query, status):
    say("Register T105, 5 kg, supplier LoomWorks.", "clarification")
    say(query, status)
    assert "registered as cotton" in say("100% cotton.")
    batches = {batch["id"]: batch for batch in chat_client.get("/records").get_json()["batches"]}
    assert (batches["T105"]["weight_kg"], batches["T105"]["supplier"]) == (5, "LoomWorks")


def test_supplier_only_turn_updates_pending_intake(say, chat_client):
    say("Register T104, 20 kg.", "clarification")
    text = say("Vendor LoomWorks.", "clarification")
    assert "supplier LoomWorks" in text
    say("100% polyester")
    records = chat_client.get("/records").get_json()
    assert next(batch for batch in records["batches"] if batch["id"] == "T104")["supplier"] == "LoomWorks"


def test_new_batch_does_not_inherit_incomplete_intake(say, chat_client):
    say("Register T105, 5 kg, supplier LoomWorks.", "clarification")
    assert "intake weight" in say("Register T106, 100% polyester.", "clarification")
    assert {batch["id"] for batch in chat_client.get("/records").get_json()["batches"]} == {"T102", "T103"}
    say("20 kg")
    batches = {batch["id"]: batch for batch in chat_client.get("/records").get_json()["batches"]}
    assert "T105" not in batches
    assert (batches["T106"]["weight_kg"], batches["T106"]["supplier"]) == (20, None)


def test_bare_follow_up_for_a_different_batch_cannot_move_intake_fields(say, chat_client):
    before = chat_client.get("/records").get_json()
    say("Register T105, 5 kg, supplier LoomWorks.", "clarification")
    text = say("T106, 100% polyester.", "clarification")
    assert "unfinished intake for T105" in text
    assert chat_client.get("/records").get_json() == before
    say("100% cotton.")
    batches = {batch["id"]: batch for batch in chat_client.get("/records").get_json()["batches"]}
    assert "T106" not in batches
    assert (batches["T105"]["weight_kg"], batches["T105"]["supplier"]) == (5, "LoomWorks")


@pytest.mark.parametrize("prefix", ["Register ", ""])
def test_same_batch_follow_up_retains_intake_fields(say, chat_client, prefix):
    say("Register T105, 5 kg, supplier LoomWorks.", "clarification")
    say(f"{prefix}T105, 100% polyester.")
    batches = {batch["id"]: batch for batch in chat_client.get("/records").get_json()["batches"]}
    assert (batches["T105"]["weight_kg"], batches["T105"]["supplier"]) == (5, "LoomWorks")


@pytest.mark.parametrize("mode", ["demo", "ollama"])
def test_negated_intake_cancels_the_draft_without_writing(tmp_path, mode):
    app = create_app({"TESTING": True, "INTERPRETER": mode, "BATCH_DATA_FILE": tmp_path / "records.json"})
    client = app.test_client()

    def send(text, ids):
        action = {"intent": "register_batch", "ids": ids}
        model_response = io.BytesIO(json.dumps({"message": {"content": json.dumps(action)}}).encode())
        with patch("interpretation.urlopen", return_value=model_response):
            return client.post("/chat", json={"message": text}).get_json()

    before = client.get("/records").get_json()
    assert send("Register T105, 5 kg, supplier LoomWorks.", ["T105"])["status"] == "clarification"
    refusal = send("Don't register T105, 100% polyester.", ["T105"])
    assert refusal["status"] == "success"
    assert "registration cancelled" in refusal["message"]
    assert send("100% polyester.", [])["status"] == "clarification"
    assert client.get("/records").get_json() == before


def test_negated_intake_for_another_batch_preserves_the_draft(say, chat_client):
    say("Register T105, 5 kg, supplier LoomWorks.", "clarification")
    assert "unfinished intake for T105" in say("Do not register T106, 100% polyester.", "clarification")
    say("100% cotton.")
    batches = {batch["id"]: batch for batch in chat_client.get("/records").get_json()["batches"]}
    assert "T106" not in batches
    assert (batches["T105"]["weight_kg"], batches["T105"]["supplier"]) == (5, "LoomWorks")


def test_cancelled_intake_does_not_carry_supplier_to_next_batch(say, chat_client):
    say("Register T101, 20 kg, supplier LoomWorks.", "clarification")
    assert "registration cancelled" in say("Cancel")
    say("Register T104, 100% cotton, 10 kg.")
    records = chat_client.get("/records").get_json()
    assert {batch["id"]: batch["supplier"] for batch in records["batches"]} == {
        "T102": None, "T103": None, "T104": None,
    }


def test_pronoun_resolves_to_previous_batch(say):
    say("Register T101, 100% cotton, 50 kg.")
    assert "T101, T103" in say("Can I mix it with T103?")


def test_pair_and_lot_references_survive_follow_up(say, chat_client):
    say("Register T101, 100% cotton, 50 kg.")
    say("Can I mix T101 with T103?")
    assert "T101, T103" in say("Create an output lot from those two.", "pending_approval")
    assert chat_client.get("/records").get_json()["output_lots"] == []
    assert "LOT-001" in say("Confirm", "simulated")
    assert "80 kg" in say("Where did that lot come from?")


def test_cancelled_lot_cannot_be_confirmed(say, chat_client):
    say("Register T101, 100% cotton, 50 kg.")
    before = chat_client.get("/records").get_json()
    say("Create an output lot from T101 and T103.", "pending_approval")
    assert "cancelled" in say("No.")
    assert "no output lot awaiting" in say("Confirm", "clarification")
    assert chat_client.get("/records").get_json() == before


def test_invalid_percentage_can_be_corrected_without_reentering_supplier(say, chat_client):
    assert "100%" in say("Register T101, 60% cotton, 50 kg, supplier P808.", "failed")
    assert all(batch["id"] != "T101" for batch in chat_client.get("/records").get_json()["batches"])
    say("100% cotton")
    records = chat_client.get("/records").get_json()
    assert next(batch for batch in records["batches"] if batch["id"] == "T101")["supplier"] == "P808"


@pytest.mark.parametrize(("suffix", "expected"), [
    (' supplier "Mill P808".', "Mill P808"),
    (".", None),
])
def test_ollama_intake_uses_only_operator_stated_supplier(tmp_path, suffix, expected):
    app = create_app({"TESTING": True, "INTERPRETER": "ollama", "BATCH_DATA_FILE": tmp_path / "records.json"})
    client = app.test_client()
    action = {"intent": "register_batch", "ids": ["T101"], "supplier": "Invented"}
    model_response = io.BytesIO(json.dumps({"message": {"content": json.dumps(action)}}).encode())
    with patch("interpretation.urlopen", return_value=model_response):
        response = client.post("/chat", json={"message": f"Register T101, 100% cotton, 50 kg{suffix}"})
    assert response.get_json()["interpreter"] == "ollama"
    assert response.get_json()["status"] == "success"
    records = client.get("/records").get_json()
    assert next(batch for batch in records["batches"] if batch["id"] == "T101")["supplier"] == expected
