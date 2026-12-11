# Group 47 · Textile Recycling Coordinator

Conversational AI assistant for a simulated textile recycling facility. Operators register intake
batches, check whether batches can be mixed, create output lots after confirmation, hold, reject or
release batches with a reason, and trace any output lot back to its source batches. All data is
synthetic.

BITS Pilani WILP · Conversational AI (S1-26_AIMLCZG521) · Assignment 1, Phase I.

## Modules

| Module | Files | Owner |
|---|---|---|
| Base layer: models, compatibility policy, persistence | `models.py`, `policy.py`, `store.py`, `config/` | Shreya Acharya (2025AB05024), coordinator |
| Language understanding and evaluation | `interpretation.py`, `eval/` | K. Kavirayani Shankara Phanindra Sarma (2025AA05471) |
| Conversation controller and live run | `conversation.py`, `scripts/` | Wali Haider (2025AB05295) |
| API, UI and report | `app.py`, `templates/`, `static/`, `report/` | P. Pagudala Sai Tarun (2025AA05408) |

Modules depend on each other only through the classes and functions in
[`docs/INTERFACES.md`](docs/INTERFACES.md).

## Run locally

~~~bash
python3 -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
INTERPRETER=demo python app.py     # Windows: python app.py uses demo mode by default
~~~

Open [the chat](http://127.0.0.1:5179/) or check storage at [the health endpoint](http://127.0.0.1:5179/health). A new records file starts with T102 (40 kg polyester) and T103 (30 kg cotton). Keep one Flask process for a given records file. The default is the rule-based interpreter. Ollama is optional and its settings are documented in [Model notes](docs/MODEL_NOTES.md) and [the environment example](.env.example).

## Try the acceptance scenarios

Stop the app and run `python scripts/reset_demo.py` to get a fresh records file (the old file and audit log are kept as `.bak` copies), then follow [the five use cases and their pass conditions](docs/USE_CASES.md). The walkthrough covers intake, compatibility, approval, hold/release, and two-way tracing.

## Run on BITS Prayogshala

From the lab's Jupyter terminal, run `bash scripts/prayogshala_start.sh`. Open the lab URL with `/lab` replaced by `/proxy/5179/` after enabling Jupyter Server Proxy. See [the lab guide](docs/PRAYOGSHALA.md) for setup and evidence capture, and [the verification evidence](evidence/README.md) for screenshots and recorded runs.

## Run the tests

~~~bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python scripts/test_table.py
~~~

GitHub Actions runs the same tests on Python 3.10 and 3.12 for every pull request.

## Scope and limitations

All inputs and output lots in the demo are synthetic. Mixing rules are specific to the supplied compatibility matrix. The rule-based interpreter handles documented phrasings, and unclear requests may require clarification. Flask keeps dialogue context in a signed session cookie. Use a stable `FLASK_SECRET_KEY` to retain sessions across restarts, and keep the key outside the repository. The JSON store uses an in-process lock. The [interface guide](docs/INTERFACES.md) explains the data flow and storage guarantees.

## License

MIT. See `LICENSE`.
