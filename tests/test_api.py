"""HTTP routes, the chat page and the trace endpoint."""
import json
import logging

import pytest

from app import create_app


@pytest.fixture
def records_path(tmp_path):
    return tmp_path / "records.json"


@pytest.fixture
def client(records_path):
    app = create_app({"TESTING": True, "INTERPRETER": "demo", "BATCH_DATA_FILE": records_path})
    return app.test_client()


def say(client, message):
    return client.post("/chat", json={"message": message}).get_json()


def test_health_ok(client):
    body = client.get("/health").get_json()
    assert (body["status"], body["storage"], body["interpreter"]) == ("ok", "ok", "demo")


def test_health_degraded_when_record_file_is_damaged(client, records_path):
    records_path.write_text("{not json")
    body = client.get("/health").get_json()
    assert (body["status"], body["storage"]) == ("degraded", "unavailable")
    assert client.get("/records").status_code == 503


def test_records_shape(client):
    body = client.get("/records").get_json()
    assert sorted(batch["id"] for batch in body["batches"]) == ["T102", "T103"]
    assert body["output_lots"] == []


def test_page_uses_relative_urls_for_the_lab_proxy(client):
    html = client.get("/").get_data(as_text=True)
    assert 'href="static/style.css"' in html
    assert 'src="static/chat.js"' in html
    script = client.get("/static/chat.js").get_data(as_text=True)
    assert "fetch('chat'" in script
    assert "fetch('/chat'" not in script
    assert "fetch('chat/clear'" in script
    assert "fetch(`trace/" in script


def test_bad_requests_return_json_errors(client):
    assert client.get("/nowhere").get_json()["status"] == "failed"
    assert client.get("/chat").status_code == 405
    assert client.post("/chat", data="plain text").status_code == 400
    assert client.post("/chat", json={"message": 5}).status_code == 400
    assert client.post("/chat", json={"message": "x" * 1001}).status_code == 400
    assert client.post("/chat", json={"message": "x" * 9000}).status_code == 413


def test_unknown_interpreter_setting_is_refused(records_path):
    with pytest.raises(ValueError):
        create_app({"TESTING": True, "INTERPRETER": "gpt", "BATCH_DATA_FILE": records_path})


def test_chat_reports_which_interpreter_answered(client):
    assert say(client, "What is the status of T102?")["interpreter"] == "demo"
    assert say(client, "Confirm")["interpreter"] == "session"


def test_clear_chat_drops_pending_lot_approval_and_preserves_records(client):
    assert say(client, "Register T101, 100% cotton, 50 kg.")["status"] == "success"
    before = client.get("/records").get_json()
    assert say(client, "Create an output lot from T101 and T103.")["status"] == "pending_approval"

    assert client.post("/chat/clear").status_code == 204
    result = say(client, "Yes")
    assert result["status"] == "clarification"
    assert "no output lot awaiting confirmation" in result["message"]
    assert client.get("/records").get_json() == before


def test_clear_chat_also_drops_unfinished_intake_and_active_batch(client):
    say(client, "What is the status of T102?")
    assert say(client, "Register T101, 50 kg.")["status"] == "clarification"

    assert client.post("/chat/clear").status_code == 204
    assert say(client, "100% cotton")["status"] == "clarification"
    assert say(client, "Hold it because the label is torn.")["status"] == "clarification"
    batches = client.get("/records").get_json()["batches"]
    assert {batch["id"]: batch["status"] for batch in batches} == {"T102": "AVAILABLE", "T103": "AVAILABLE"}


def test_trace_lot_returns_its_source_batches(client):
    say(client, "Register T101, 100% cotton, 50 kg.")
    say(client, "Create an output lot from T101 and T103.")
    say(client, "Confirm")
    body = client.get("/trace/lot-001").get_json()
    assert (body["kind"], body["status"], body["lot"]["id"]) == ("lot", "success", "LOT-001")
    assert [batch["id"] for batch in body["batches"]] == ["T101", "T103"]
    assert "80 kg" in body["message"]


def test_trace_batch_returns_the_lot_it_went_into(client):
    say(client, "Register T101, 100% cotton, 50 kg.")
    say(client, "Create an output lot from T101 and T103.")
    say(client, "Confirm")
    body = client.get("/trace/T101").get_json()
    assert (body["kind"], [lot["id"] for lot in body["lots"]]) == ("batch", ["LOT-001"])


def test_trace_batch_not_yet_used_says_so(client):
    body = client.get("/trace/T102").get_json()
    assert body["lots"] == [] and "has not gone into an output lot" in body["message"]


def test_reserved_lot_prefix_is_refused_at_intake(client):
    before = client.get("/records").get_json()
    result = say(client, "Register LOT-001, 100% cotton, 50 kg.")
    assert result["status"] == "failed"
    assert "reserved for output lots" in result["message"]
    assert client.get("/records").get_json() == before


def test_legacy_batch_remains_traceable_even_if_a_lot_shares_its_id(client, records_path):
    snapshot = json.loads(records_path.read_text())
    legacy = snapshot["batches"].pop("T103")
    legacy["id"] = "LOT-001"
    snapshot["batches"]["LOT-001"] = legacy
    records_path.write_text(json.dumps(snapshot))

    assert client.get("/trace/LOT-001").get_json()["kind"] == "batch"
    assert "has not gone into" in say(client, "Trace LOT-001")["message"]
    assert say(client, "Trace lot LOT-001")["status"] == "failed"
    assert say(client, "Register T101, 100% cotton, 50 kg.")["status"] == "success"
    assert say(client, "Create an output lot from T101 and LOT-001.")["status"] == "pending_approval"
    assert say(client, "Confirm")["status"] == "simulated"

    assert client.get("/trace/LOT-001").get_json()["kind"] == "lot"
    forward = client.get("/trace/LOT-001?kind=batch").get_json()
    assert (forward["kind"], [lot["id"] for lot in forward["lots"]]) == ("batch", ["LOT-001"])
    assert client.get("/trace/LOT-001?kind=lot").get_json()["kind"] == "lot"
    assert client.get("/trace/LOT-001?kind=invalid").status_code == 400
    assert "was consumed into" in say(client, "Trace batch LOT-001")["message"]
    assert "traces back" in say(client, "Trace lot LOT-001")["message"]


def test_trace_unknown_ids_return_404_json(client):
    for identifier in ("LOT-999", "T999"):
        response = client.get(f"/trace/{identifier}")
        assert response.status_code == 404
        assert response.get_json()["status"] == "failed"


def test_trace_with_unreadable_records_returns_503(client, records_path):
    records_path.write_text("{not json")
    assert client.get("/trace/T102").status_code == 503


def test_missing_secret_key_logs_a_warning(records_path, monkeypatch, caplog):
    monkeypatch.delenv("FLASK_SECRET_KEY", raising=False)
    with caplog.at_level(logging.WARNING):
        create_app({"TESTING": True, "BATCH_DATA_FILE": records_path})
    assert "FLASK_SECRET_KEY is not set" in caplog.text


def test_secret_key_from_environment_is_silent(records_path, monkeypatch, caplog):
    monkeypatch.setenv("FLASK_SECRET_KEY", "a-long-test-key")
    with caplog.at_level(logging.WARNING):
        create_app({"TESTING": True, "BATCH_DATA_FILE": records_path})
    assert "FLASK_SECRET_KEY" not in caplog.text
