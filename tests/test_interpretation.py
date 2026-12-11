"""Interpretation checks: model replies (mocked), stated-field verification, units, duplicates."""
import io
import json
import unittest
from unittest.mock import patch

from interpretation import OllamaInterpreter, explicit_ids, interpret_demo, parse_weight, verify_fields


def model_reply(action):
    return io.BytesIO(json.dumps({"message": {"content": json.dumps(action)}}).encode())


def raw_reply(body):
    return io.BytesIO(json.dumps(body).encode())


class InterpretationTests(unittest.TestCase):
    def setUp(self):
        self.model = OllamaInterpreter("http://127.0.0.1:11434", "test-model", timeout=5)

    def call(self, message, action):
        with patch("interpretation.urlopen", return_value=model_reply(action)):
            return self.model(message)

    def test_ids_in_reason_or_supplier_are_not_records(self):
        self.assertEqual(explicit_ids("Hold T102 because the Q4 audit failed"), ["T102"])
        self.assertEqual(explicit_ids("Register T113, 100% cotton, 25 kg from supplier B2B"), ["T113"])
        self.assertEqual(explicit_ids("Create an output lot from T101 and T103"), ["T101", "T103"])
        action = interpret_demo("Hold T102 because the Q4 audit failed")
        self.assertEqual((action["ids"], action["reason"]), (["T102"], "the Q4 audit failed"))

    def test_model_success_returns_the_verified_action(self):
        action = self.call("Can I mix T101 with T102?", {"intent": "check_mix", "ids": ["t101", "t102"]})
        self.assertEqual((action["intent"], action["ids"]), ("check_mix", ["T101", "T102"]))

    def test_model_ids_checked_against_request_text(self):
        action = self.call("Hold T102 because the Q4 audit failed",
                           {"intent": "set_disposition", "ids": ["T102"], "status": "ON_HOLD", "reason": "the Q4 audit failed"})
        self.assertEqual(action["reason"], "the Q4 audit failed")

    def test_model_invented_id_is_rejected(self):
        with patch("interpretation.urlopen", return_value=model_reply({"intent": "check_mix", "ids": ["T999", "T103"]})):
            with self.assertRaises(RuntimeError):
                self.model("Can I mix T102 and T103?")

    def test_model_dropped_id_is_rejected(self):
        with patch("interpretation.urlopen", return_value=model_reply({"intent": "check_mix", "ids": ["T102"]})):
            with self.assertRaises(RuntimeError):
                self.model("Can I mix T102 and T103?")

    def test_help_intent_skips_the_id_check(self):
        action = self.call("hello", {"intent": "help", "ids": []})
        self.assertEqual(action["intent"], "help")

    def test_connection_failure_raises_runtime_error(self):
        for error in (OSError("connection refused"), TimeoutError("timed out")):
            with self.subTest(error=error), patch("interpretation.urlopen", side_effect=error):
                with self.assertRaises(RuntimeError):
                    self.model("Can I mix T102 and T103?")

    def test_invalid_model_output_raises_runtime_error(self):
        bodies = {
            "not json": {"message": {"content": "not json at all"}},
            "missing message": {"done": True},
            "unknown intent": {"message": {"content": json.dumps({"intent": "delete_everything", "ids": []})}},
            "non-object action": {"message": {"content": json.dumps(["check_mix"])}},
            "ids not a list": {"message": {"content": json.dumps({"intent": "check_mix", "ids": "T102"})}},
            "ids not strings": {"message": {"content": json.dumps({"intent": "check_mix", "ids": [102, 103]})}},
            "too many ids": {"message": {"content": json.dumps({"intent": "check_mix", "ids": [f"T{n}" for n in range(100, 125)]})}},
        }
        for name, body in bodies.items():
            with self.subTest(name), patch("interpretation.urlopen", return_value=raw_reply(body)):
                with self.assertRaises(RuntimeError):
                    self.model("Can I mix T102 and T103?")

    def test_invented_reason_is_dropped(self):
        action = self.call("Hold T102", {"intent": "set_disposition", "ids": ["T102"], "status": "ON_HOLD", "reason": "Quality issue"})
        self.assertIsNone(action["reason"])

    def test_paraphrased_reason_replaced_by_operator_words(self):
        action = self.call("Hold T102 because the inspection is incomplete.",
                           {"intent": "set_disposition", "ids": ["T102"], "status": "ON_HOLD", "reason": "Inspection pending"})
        self.assertEqual(action["reason"], "the inspection is incomplete")

    def test_invented_composition_and_weight_are_dropped(self):
        action = self.call("Register T120, cotton, 40 kg",
                           {"intent": "register_batch", "ids": ["T120"], "weight_kg": 40, "composition": {"cotton": 100}})
        self.assertIsNone(action["composition"])
        self.assertEqual(action["weight_kg"], 40)
        action = self.call("Register T121, 100% cotton",
                           {"intent": "register_batch", "ids": ["T121"], "weight_kg": 50, "composition": {"cotton": 100}})
        self.assertIsNone(action["weight_kg"])
        self.assertEqual(action["composition"], {"cotton": 100})

    def test_float_noise_in_the_model_weight_is_accepted(self):
        action = self.call("add T202, 100% polyester, 12.5 kgs",
                           {"intent": "register_batch", "ids": ["T202"], "weight_kg": 12.5000000000000015})
        self.assertEqual(action["weight_kg"], 12.5)
        action = self.call("Register T206, 100% cotton, 1.5 tonnes",
                           {"intent": "register_batch", "ids": ["T206"], "weight_kg": 1500.0000000000002})
        self.assertEqual(action["weight_kg"], 1500.0)

    def test_stated_intake_fields_the_model_left_out_are_filled_in(self):
        action = self.call("add T202, 100% polyester, 12.5 kgs", {"intent": "register_batch", "ids": ["T202"]})
        self.assertEqual((action["weight_kg"], action["composition"]), (12.5, {"polyester": 100.0}))
        action = self.call("Register T104, unknown composition, 10 kg.", {"intent": "register_batch", "ids": ["T104"], "weight_kg": 10})
        self.assertEqual((action["weight_kg"], action["composition"]), (10.0, {}))

    def test_intake_fields_are_not_invented_when_not_stated(self):
        action = self.call("Register T105, 50 kg", {"intent": "register_batch", "ids": ["T105"], "weight_kg": 50})
        self.assertEqual((action["weight_kg"], action.get("composition")), (50.0, None))

    def test_model_fibre_short_name_is_replaced_by_the_stated_composition(self):
        action = self.call("Register T204, 60% cotton, 40% poly, 22 kg",
                           {"intent": "register_batch", "ids": ["T204"], "weight_kg": 22, "composition": {"cotton": 60, "poly": 40}})
        self.assertEqual(action["composition"], {"cotton": 60.0, "polyester": 40.0})

    def test_missing_status_is_taken_from_the_operator_words(self):
        cases = [
            ("Hold T102 because the inspection is incomplete.", "ON_HOLD"),
            ("reject T104 because it is contaminated", "REJECTED"),
            ("release T102 because the batch was rejected earlier", "AVAILABLE"),
            ("Put T102 aside, the bale is wet", "ON_HOLD"),
        ]
        for message, status in cases:
            with self.subTest(message=message):
                action = self.call(message, {"intent": "set_disposition", "ids": ["T102" if "T102" in message else "T104"]})
                self.assertEqual(action["status"], status)

    def test_shortened_reason_is_replaced_by_the_full_operator_words(self):
        action = self.call("reject T104 because it is contaminated",
                           {"intent": "set_disposition", "ids": ["T104"], "status": "REJECTED", "reason": "contaminated"})
        self.assertEqual(action["reason"], "it is contaminated")

    def test_model_cannot_choose_a_disposition_mentioned_only_in_the_reason(self):
        action = self.call("Put T102 aside because the label says reject.",
                           {"intent": "set_disposition", "ids": ["T102"], "status": "REJECTED"})
        self.assertEqual(action["status"], "ON_HOLD")
        self.assertEqual(action["reason"], "the label says reject")

    def test_model_ids_for_a_pronoun_request_are_rejected(self):
        with patch("interpretation.urlopen", return_value=model_reply({"intent": "create_output_lot", "ids": ["T103", "T104"]})):
            with self.assertRaises(RuntimeError):
                self.model("Create an output lot from those two.")

    def test_unknown_composition_needs_the_word(self):
        self.assertEqual(verify_fields({"composition": {}}, "Register T104, unknown composition, 10 kg")["composition"], {})
        self.assertIsNone(verify_fields({"composition": {}}, "Register T104, 10 kg")["composition"])

    def test_invented_status_is_dropped(self):
        self.assertIsNone(verify_fields({"status": "REJECTED"}, "Hold T102 because wet")["status"])
        self.assertEqual(verify_fields({"status": "ON_HOLD"}, "Hold T102 because wet")["status"], "ON_HOLD")
        self.assertEqual(verify_fields({"status": "ON_HOLD"}, "Put T102 aside")["status"], "ON_HOLD")

    def test_list_status_comes_from_the_message(self):
        action = self.call("list batches on hold", {"intent": "list_batches", "ids": [], "status": "REJECTED"})
        self.assertEqual(action["status"], "ON_HOLD")

    def test_weight_units(self):
        self.assertEqual(parse_weight("2 tonnes"), 2000)
        self.assertEqual(parse_weight("20 kilograms"), 20)
        self.assertEqual(parse_weight("1.5 t of polyester"), 1500)
        self.assertEqual(parse_weight("50kg"), 50)
        self.assertIsNone(parse_weight("50 bales"))

    def test_duplicate_fibre_reported(self):
        action = interpret_demo("Register T110, 50% cotton, 50% cotton, 20 kg")
        self.assertEqual(action["error"], "List each fibre only once.")
        self.assertIsNone(action["composition"])

    def test_request_goes_to_the_chat_endpoint_with_the_schema(self):
        with patch("interpretation.urlopen", return_value=model_reply({"intent": "help", "ids": []})) as send:
            self.model("hello")
        request = send.call_args.args[0]
        payload = json.loads(request.data)
        self.assertTrue(request.full_url.endswith("/api/chat"))
        self.assertEqual((payload["model"], payload["stream"], payload["options"]["temperature"]), ("test-model", False, 0))
        self.assertIn("intent", payload["format"]["properties"])

    def test_timeout_is_used(self):
        with patch("interpretation.urlopen", return_value=model_reply({"intent": "help", "ids": []})) as send:
            self.model("hello")
        self.assertEqual(send.call_args.kwargs["timeout"], 5)


if __name__ == "__main__":
    unittest.main()
