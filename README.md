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

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest -q
```

Settings are listed in `.env.example`.

## Status

- [x] Base layer: models, policy, store and their tests
- [ ] Interpretation and evaluation
- [ ] Conversation controller
- [ ] API and chat page
- [ ] Live run on BITS Prayogshala, evidence and report

## License

MIT. See `LICENSE`.
