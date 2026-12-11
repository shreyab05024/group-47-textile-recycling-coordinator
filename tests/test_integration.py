"""End-to-end check across every layer: chat -> interpretation -> conversation -> policy -> store.

Each test drives the real Flask app with the rule-based interpreter, then reads the saved records
file and audit log directly, so a reply can't claim a change the store did not make.
"""

import json

import pytest

from app import create_app
from store import BatchStore


def make_client(records_file, **config):
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "integration-test",
        "INTERPRETER": "demo",
        "BATCH_DATA_FILE": records_file,
        **config,
    })
    return app.test_client()


def chat(client, message, status):
    response = client.post("/chat", json={"message": message})
    result = response.get_json()
    assert response.status_code == 200 and result["status"] == status, (message, result)
    return result["message"]


def saved(records_file):
    return json.loads(records_file.read_text(encoding="utf-8"))


def test_full_operator_session_is_saved_audited_and_traceable(tmp_path, policy):
    records_file = tmp_path / "records.json"
    client = make_client(records_file)

    # Intake over two turns, then an incompatible mix that must not write anything.
    chat(client, 'Register T101, 50 kg, supplier "Demo Mill P808".', "clarification")
    chat(client, "100% cotton", "success")
    before = saved(records_file)
    chat(client, "Can I mix T101 with T102?", "failed")
    assert saved(records_file) == before

    # A lot is only written after approval, and its sources are consumed in the same write.
    chat(client, "Create an output lot from T101 and T103.", "pending_approval")
    assert saved(records_file)["output_lots"] == {}
    assert "LOT-001" in chat(client, "Confirm", "simulated")

    # Hold and release with reasons.
    chat(client, "Hold T102 because the label is torn.", "success")
    chat(client, "Release T102 because the label was replaced.", "success")

    records = saved(records_file)
    assert records["output_lots"]["LOT-001"]["source_batch_ids"] == ["T101", "T103"]
    assert records["output_lots"]["LOT-001"]["total_input_weight_kg"] == 80
    assert {bid: records["batches"][bid]["status"] for bid in ("T101", "T102", "T103")} == {
        "T101": "CONSUMED",
        "T102": "AVAILABLE",
        "T103": "CONSUMED",
    }
    assert records["batches"]["T101"]["supplier"] == "Demo Mill P808"

    # The audit log lists exactly the committed changes, in order; the failed mix is absent.
    store = BatchStore(records_file, policy)
    assert [(e["action"], e["ids"], e["detail"]) for e in store.audit_entries()] == [
        ("register", ["T101"], None),
        ("create_output_lot", ["T101", "T103"], None),
        ("set_disposition", ["T102"], "ON_HOLD"),
        ("set_disposition", ["T102"], "AVAILABLE"),
    ]

    # Trace works in both directions through the API.
    lot = client.get("/trace/LOT-001").get_json()
    assert lot["kind"] == "lot" and [b["id"] for b in lot["batches"]] == ["T101", "T103"]
    batch = client.get("/trace/t101").get_json()
    assert batch["kind"] == "batch" and [l["id"] for l in batch["lots"]] == ["LOT-001"]


def test_records_survive_an_app_restart(tmp_path):
    records_file = tmp_path / "records.json"
    first = make_client(records_file)
    chat(first, "Register T101, 100% cotton, 50 kg.", "success")
    chat(first, "Create an output lot from T101 and T103.", "pending_approval")
    chat(first, "Confirm", "simulated")

    second = make_client(records_file)  # a new process reading the same file
    records = second.get("/records").get_json()
    assert [lot["id"] for lot in records["output_lots"]] == ["LOT-001"]
    assert "LOT-001" in second.get("/trace/T103").get_json()["message"]

    # The next lot gets a new ID rather than overwriting LOT-001.
    chat(second, "Register T104, 100% polyester, 20 kg.", "success")
    chat(second, "Create an output lot from T102 and T104.", "pending_approval")
    assert "LOT-002" in chat(second, "Confirm", "simulated")


def test_app_refuses_to_start_with_a_broken_policy_file(tmp_path):
    from policy import PolicyConfigError

    bad_policy = tmp_path / "policy.json"
    bad_policy.write_text(json.dumps({"mixable_classes": ["WOOL"], "blend_fibres": ["cotton"], "blend_tolerance_pct": 10}))
    with pytest.raises(PolicyConfigError, match="mixable_classes"):
        make_client(tmp_path / "records.json", POLICY_FILE=bad_policy)
    assert not (tmp_path / "records.json").exists()
