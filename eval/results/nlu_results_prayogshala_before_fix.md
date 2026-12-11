# Interpreter evaluation

Run on Linux-6.8.0-149-generic-x86_64-with-glibc2.39, Python 3.12.3.

| Interpreter | Utterances | Intent acc. | Macro-F1 | ID exact | Slot acc. | Wrong action on out-of-scope | Median ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| rule-based | 108 | 0.944 | 0.951 | 0.954 | 1.0 | 0/16 | 0.013 | 0.019 |
| ollama:qwen3:4b-instruct-2507-q4_K_M | 108 | 0.963 | 0.97 | 0.981 | 0.308 | 0/16 | 243.798 | 661.577 |

## rule-based: accuracy by group

- documented: 1.0
- heldout: 1.0
- outofscope: 1.0
- hard: 1.0
- extended: 1.0
- unseen: 0.7

Per intent (precision / recall / F1 / support):

- register_batch: 1.0 / 0.923 / 0.96 / 13
- check_mix: 1.0 / 1.0 / 1.0 / 13
- set_disposition: 1.0 / 0.929 / 0.963 / 14
- create_output_lot: 1.0 / 0.909 / 0.952 / 11
- trace_output_lot: 1.0 / 1.0 / 1.0 / 11
- query_batch: 1.0 / 0.818 / 0.9 / 11
- list_batches: 1.0 / 0.889 / 0.941 / 9
- explain_disposition: 1.0 / 1.0 / 1.0 / 10
- help: 0.727 / 1.0 / 0.842 / 16

Intent misses:

- "let T103 go, the inspection passed" expected set_disposition, got help
- "what's the current state of T102" expected query_batch, got help
- "is T101 still available" expected query_batch, got help
- "we got a new batch T402: 100% cotton, 15 kg" expected register_batch, got help
- "I'd like to merge T101 and T103 into one lot" expected create_output_lot, got help
- "are there any batches on hold" expected list_batches, got help

## ollama:qwen3:4b-instruct-2507-q4_K_M: accuracy by group

- documented: 0.769
- heldout: 1.0
- outofscope: 1.0
- hard: 0.9
- extended: 1.0
- unseen: 1.0

Per intent (precision / recall / F1 / support):

- register_batch: 1.0 / 0.923 / 0.96 / 13
- check_mix: 1.0 / 0.923 / 0.96 / 13
- set_disposition: 1.0 / 1.0 / 1.0 / 14
- create_output_lot: 0.909 / 0.909 / 0.909 / 11
- trace_output_lot: 0.917 / 1.0 / 0.957 / 11
- query_batch: 1.0 / 1.0 / 1.0 / 11
- list_batches: 1.0 / 1.0 / 1.0 / 9
- explain_disposition: 1.0 / 0.9 / 0.947 / 10
- help: 1.0 / 1.0 / 1.0 / 16

Intent misses:

- "Register T101, 100% cotton, 50 kg." expected register_batch, got FAILED
- "Can I mix it with T103?" expected check_mix, got create_output_lot
- "Create an output lot from those two." expected create_output_lot, got FAILED
- "what happened to T104" expected explain_disposition, got trace_output_lot

Slot misses:

- "add T202, 100% polyester, 12.5 kgs" expected {'weight_kg': 12.5, 'composition': {'polyester': 100.0}}, got {'weight_kg': None, 'composition': None}
- "record intake T203 100% cotton 8 kilos" expected {'weight_kg': 8.0, 'composition': {'cotton': 100.0}}, got {'weight_kg': None, 'composition': None}
- "Register T204, 60% cotton, 40% poly, 22 kg" expected {'weight_kg': 22.0, 'composition': {'cotton': 60.0, 'polyester': 40.0}}, got {'weight_kg': 22, 'composition': {'cotton': 60, 'poly': 40}}
- "Register T104, unknown composition, 10 kg." expected {'weight_kg': 10.0, 'composition': {}}, got {'weight_kg': 10, 'composition': None}
- "Register T105, 50 kg" expected {'weight_kg': 50.0, 'composition': None}, got {'weight_kg': None, 'composition': None}
- "Hold T102 because the inspection is incomplete." expected {'status': 'ON_HOLD', 'reason': 'the inspection is incomplete'}, got {'status': None, 'reason': 'the inspection is incomplete'}
- "reject T104 because it is contaminated" expected {'status': 'REJECTED', 'reason': 'it is contaminated'}, got {'status': None, 'reason': 'contaminated'}
- "release T102 because inspection passed" expected {'status': 'AVAILABLE', 'reason': 'inspection passed'}, got {'status': None, 'reason': 'inspection passed'}
- "Register T206, 100% cotton, 1.5 tonnes" expected {'weight_kg': 1500.0, 'composition': {'cotton': 100.0}}, got {'weight_kg': None, 'composition': None}
