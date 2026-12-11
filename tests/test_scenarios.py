"""Check observable outcomes of the Phase I operator scenarios."""

from itertools import permutations

import pytest


def test_s1_register_and_classify(say, chat_client):
    assert "registered as cotton" in say("Register T101, 100% cotton, 50 kg.")
    records = chat_client.get("/records").get_json()
    batch = next(batch for batch in records["batches"] if batch["id"] == "T101")
    assert (batch["classification"], batch["status"], batch["weight_kg"]) == ("COTTON", "AVAILABLE", 50)


def test_s2_block_incompatible_mix_without_writing(say, chat_client):
    say("Register T101, 100% cotton, 50 kg.")
    before = chat_client.get("/records").get_json()
    assert "incompatible" in say("Can I mix T101 with T102?", "failed")
    assert chat_client.get("/records").get_json() == before


def test_blends_outside_tolerance_are_blocked_in_every_order(say, chat_client):
    say("Register T201, 50% cotton, 50% polyester, 10 kg.")
    say("Register T202, 40% cotton, 60% polyester, 10 kg.")
    say("Register T203, 60% cotton, 40% polyester, 10 kg.")
    before = chat_client.get("/records").get_json()
    for order in permutations(("T201", "T202", "T203")):
        ids = ", ".join(order)
        assert "differ by 20 percentage points" in say(f"Can I mix {ids}?", "failed")
        assert "differ by 20 percentage points" in say(f"Create an output lot from {ids}.", "failed")
        assert "no output lot awaiting confirmation" in say("Confirm", "clarification")
    assert chat_client.get("/records").get_json() == before


def test_s3_create_lot_only_after_approval(say, chat_client):
    say("Register T101, 100% cotton, 50 kg.")
    assert "Confirm" in say("Create an output lot from T101 and T103.", "pending_approval")
    before = chat_client.get("/records").get_json()
    assert before["output_lots"] == []
    assert all(batch["status"] == "AVAILABLE" for batch in before["batches"])
    assert "Simulated output lot LOT-001" in say("Confirm", "simulated")
    after = chat_client.get("/records").get_json()
    assert after["output_lots"][0]["source_batch_ids"] == ["T101", "T103"]
    assert {batch["id"] for batch in after["batches"] if batch["status"] == "CONSUMED"} == {"T101", "T103"}


def test_s4_hold_explain_and_release(say, chat_client):
    say("Hold T102 because the label is torn.")
    assert "label is torn" in say("Why is T102 on hold?")
    assert "T102" in say("List batches on hold")
    say("Release T102 because the label was replaced.")
    records = chat_client.get("/records").get_json()
    batch = next(batch for batch in records["batches"] if batch["id"] == "T102")
    assert batch["status"] == "AVAILABLE"
    assert [event["reason"] for event in batch["history"][-2:]] == ["the label is torn", "the label was replaced"]


def test_s5_trace_from_lot_to_batches_and_back(say, chat_client):
    say("Register T101, 100% cotton, 50 kg.")
    say("Create an output lot from T101 and T103.", "pending_approval")
    say("Confirm", "simulated")
    reply = say("Trace LOT-001")
    assert "T101 (50 kg received), T103 (30 kg received)" in reply
    assert "80 kg" in reply
    assert "LOT-001" in say("Trace T101")
    trace = chat_client.get("/trace/LOT-001").get_json()
    assert trace["lot"]["total_input_weight_kg"] == 80


@pytest.mark.parametrize(("message", "fragment"), [
    ("Register T101, 100% cotton, -10 kg.", "positive intake weight"),
    ("Can I mix T103 with T999?", "T999 was not found"),
])
def test_negative_requests_leave_records_unchanged(say, chat_client, message, fragment):
    before = chat_client.get("/records").get_json()
    assert fragment in say(message, "failed")
    assert chat_client.get("/records").get_json() == before
    assert "polyester" in say("What is the status of T102?")
