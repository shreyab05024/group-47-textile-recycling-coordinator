# Model notes

## Interpreter modes

| Mode | Setting | When used |
|---|---|---|
| rule-based | `INTERPRETER=demo` | Always available. Also the fallback when the model fails |
| model | `INTERPRETER=ollama` | When the Ollama server answers and returns a valid, verified result |

## Model settings

| Item | Value |
|---|---|
| Model | `qwen3:4b-instruct-2507-q4_K_M` (Qwen3-4B-Instruct-2507, 4-bit Q4_K_M) |
| Runtime | Ollama local HTTP API, `/api/chat` |
| Output | JSON schema passed in `format` (`SCHEMA` in `interpretation.py`) |
| temperature | 0 |
| num_ctx | 4096 |
| num_predict | 350 |
| timeout | `OLLAMA_TIMEOUT`, default 30 s per request |

## How the model output is checked

1. The reply must be JSON and the intent must be one of the allowed actions.
2. `ids` must be a list of at most 20 strings.
3. Unless the intent is `help`, the IDs must equal the IDs found in the message by pattern. A model that drops or invents an ID is rejected.
4. `verify_fields` compares the weight, percentages, status and reason with what the message says. Anything the operator did not state is set to null, and a reworded reason is replaced by the operator's own words. IDs inside a reason or a supplier name are ignored.
5. Any failure raises `RuntimeError`, and the app uses the rule-based interpreter. The page badge shows "Fallback".

The model never sees stored records and never writes anything. These checks are covered by mocked tests in `tests/test_interpretation.py` (success, connection failure, invalid output, invented and dropped IDs, invented fields).

## Evaluation data

`eval/utterances.json` holds 108 labelled messages in six groups.

| Group | Messages | Purpose |
|---|---|---|
| documented | 13 | Examples from the README |
| heldout | 29 | Paraphrases written after the first rules |
| outofscope | 8 | Should give `help` |
| hard | 10 | Phrasing the first rules did not cover |
| extended | 28 | Further phrasings and out-of-scope requests, written to find gaps in the rules |
| unseen | 20 | Written after the rules were changed and not used to tune them |

The `hard` and `extended` groups were used to improve the rules, so they no longer measure unseen language. `unseen` is the fair figure.

## Rule-based results

Measured with `python eval/run_eval.py --repeats 20` on Windows, Python 3.10.

| Measure | Before the rule changes | After |
|---|---|---|
| Intent accuracy, `hard` group (10) | 0.2 | 1.0 |
| Intent accuracy, `extended` group (28) | 0.39 | 1.0 |
| Intent accuracy, `unseen` group (20) | 0.5 | 0.7 |
| Intent accuracy, all 108 | 0.676 | 0.944 |
| Macro-F1, all 108 | not recorded | 0.951 |
| Slot accuracy (weight, composition; 13 cases) | 1.0 | 1.0 |
| Out-of-scope messages wrongly acted on | 0 of 8 | 0 of 16 |
| Median / 95th percentile latency | 0.019 ms / 0.046 ms | 0.01 ms / 0.028 ms |

The `unseen` misses are all returned as `help`, never as a wrong action: "let T103 go, the inspection passed", "what's the current state of T102", "is T101 still available", "we got a new batch T402: 100% cotton, 15 kg", "I'd like to merge T101 and T103 into one lot" and "are there any batches on hold". The rules cover common phrasings but cannot cover every one. Phrasing beyond the rules is what the model mode is for.

What changed in the rules: new verbs for intake ("log", "intake", "received", "new bale"), holds and rejections ("quarantine", "put aside", "get rid of", "discard"), mix questions ("together", "blend", "okay with"), lot creation ("turn ... into", "make a lot"), trace questions ("end up in", "went into", "made up"), "how come" and "what happened to" for explanations, listing questions ("what batches"), and "percent" written as a word. Fibre percentages are still never assumed, so "all cotton" asks for the percentage.

## Model results on Prayogshala

Measured on 11 December 2026 at commit 1ed0c61 on a Prayogshala NVIDIA A40 (48 GB), Python 3.12.3, with
`python eval/run_eval.py --ollama --repeats 20 --tag prayogshala_after_fix`.

| Interpreter | Intent acc. | Macro-F1 | ID exact | Slot acc. | Out-of-scope acted on | Median / p95 ms |
|---|---|---|---|---|---|---|
| rule-based | 0.944 | 0.951 | 0.954 | 1.0 | 0/16 | 0.012 / 0.027 |
| Qwen, before the field fix (edb767a) | 0.963 | 0.970 | 0.981 | 0.308 | 0/16 | 243.8 / 661.6 |
| Qwen, after the field fix | 0.972 | 0.975 | 0.991 | 1.0 | 0/16 | 214.8 / 585.9 |
| Qwen with rule fallback (what the app does) | 0.981 | 0.980 | 0.991 | 1.0 | 0/16 | 218.5 / 556.4 |

Field verification (b0316ad) raised slot accuracy from 0.308 to 1.0. Qwen scores 1.0 on the `unseen`
group, against 0.7 for the rules. Remaining model misses: "Can I mix it with T103?" (read as a lot
request) and "what happened to T104" (read as a trace). Files: `eval/results/nlu_results_prayogshala_after_fix.*`,
the console log and commit file next to them, and screenshots 03-05 in `evidence/screenshots/`.

## Measuring the model

```bash
python eval/run_eval.py --repeats 20                              # rule-based
python eval/run_eval.py --ollama --repeats 20 --tag prayogshala   # rule-based and model, on a machine running Ollama
```

The script records intent accuracy, macro-F1, ID exact match, slot accuracy, how often an out-of-scope message triggered an action, and median and 95th percentile latency per message. The `--tag` option adds a suffix to the result files so a model run does not overwrite the rule-based results.
