# Interpreter evaluation

Run on Windows-10-10.0.26200-SP0, Python 3.10.11.

| Interpreter | Utterances | Intent acc. | Macro-F1 | ID exact | Slot acc. | Wrong action on out-of-scope | Median ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| rule-based | 60 | 0.867 | 0.89 | 0.867 | 1.0 | 0/8 | 0.019 | 0.046 |

## rule-based: accuracy by group

- documented: 1.0
- heldout: 1.0
- outofscope: 1.0
- hard: 0.2

Per intent (precision / recall / F1 / support):

- register_batch: 1.0 / 0.875 / 0.933 / 8
- check_mix: 1.0 / 0.75 / 0.857 / 8
- set_disposition: 1.0 / 0.714 / 0.833 / 7
- create_output_lot: 1.0 / 0.857 / 0.923 / 7
- trace_output_lot: 1.0 / 0.833 / 0.909 / 6
- query_batch: 1.0 / 1.0 / 1.0 / 6
- list_batches: 1.0 / 1.0 / 1.0 / 5
- explain_disposition: 1.0 / 0.8 / 0.889 / 5
- help: 0.5 / 1.0 / 0.667 / 8

Intent misses:

- "T101 and T103, can they go together?" expected check_mix, got help
- "I want to know whether T101 is okay with T103" expected check_mix, got help
- "Put T102 aside, the bale is wet" expected set_disposition, got help
- "get rid of T104, it is contaminated" expected set_disposition, got help
- "what happened to T104" expected explain_disposition, got help
- "new bale T301: all cotton, 25 kg" expected register_batch, got help
- "make a lot out of T101 plus T103" expected create_output_lot, got help
- "which lot did T101 end up in" expected trace_output_lot, got help
