# Interpreter evaluation

Run on Windows-10-10.0.26200-SP0, Python 3.10.11.

| Interpreter | Utterances | Intent acc. | Macro-F1 | ID exact | Slot acc. | Wrong action on out-of-scope | Median ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| rule-based | 108 | 0.944 | 0.951 | 0.954 | 1.0 | 0/16 | 0.01 | 0.028 |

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
