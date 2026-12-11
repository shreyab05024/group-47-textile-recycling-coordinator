# Phase I verification evidence

## BITS Prayogshala rerun after B26 and B27

The Conversational AI lab ran revision **e510251** in rule-based mode on Linux with Python 3.12.3.
Flask started with healthy storage. On this revision, **136 tests and 48 subtests passed**, and the
live HTTP runner passed all five positive and two negative scenarios using fresh synthetic records.
The two conversation regressions are covered by the pytest run.

- [Git revision and runtime](prayogshala-e510251/environment.log)
- [Flask startup and requests](prayogshala-e510251/app.log) and [health response](prayogshala-e510251/health.json)
- [Pytest results](prayogshala-e510251/pytest.log)
- [HTTP scenario results](prayogshala-e510251/scenarios.log) and [transcript](prayogshala-e510251/scenarios.md)

## BITS Prayogshala browser run

The Conversational AI lab ran team revision **32bbba1** in rule-based mode. The terminal screenshot ties the evidence to the submitted team repository and shows **111 tests and 48 subtests passing on the lab**. The application code restored by B17 matches this lab-tested revision.

| Evidence | What it shows |
|---|---|
| [Startup and pytest](screenshots/01-prayogshala-startup-and-tests.jpg) | Team commit, Linux/Python runtime, Flask startup, healthy storage, and passing tests |
| [Chat through the lab proxy](screenshots/02-prayogshala-chat-proxy-url.jpg) | Live UI with the Jupyter proxy address and the recorded simulated lot |
| [Blocked mix and context](screenshots/03-prayogshala-blocked-mix-and-context.jpg) | Cotton/polyester mix blocked and “it” resolved in the next request |
| [Pending approval](screenshots/04-prayogshala-pending-approval.jpg) | Confirmation prompt while the output-lots panel is empty |
| [Confirmed lot and trace](screenshots/05-prayogshala-confirmed-lot-and-trace.jpg) | LOT-001 and its two sources, with 80 kg total input |

The proxy URL in the screenshot belongs to that lab session. The screenshot is evidence of the run.

## Local verification after the restore

- [Pytest log](logs/local-post-restore-pytest.log)
- [HTTP scenario results](logs/local-post-restore-scenarios.log)
- [HTTP transcript with five positive and two negative scenarios](transcripts/local-post-restore-scenarios.md)

This run used the B17 interpreter and a fresh synthetic data file. It checked the stated supplier, approval before persistence, hold/release, traceability, and recovery from invalid inputs.

## Ollama baseline on Prayogshala

The [GPU screenshot](screenshots/prayogshala_01_ollama_model_on_gpu.png), [evaluation screenshot](screenshots/prayogshala_02_model_evaluation_before_fix.png), and [benchmark results](../eval/results/nlu_results_prayogshala_before_fix.md) were captured before the model field-extraction fix. Use them as the baseline when comparing a future rerun.
