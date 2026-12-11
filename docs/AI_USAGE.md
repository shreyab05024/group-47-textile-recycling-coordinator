# Source reuse and AI assistance

## Reused project code

The earlier Group 47 implementation is in [the original coordinator repository](https://github.com/2025ab05295-cyber/group-47-textile-coordinator-agent/tree/ff9009f30cc361d1f2b743aed7a1fabd398a1ef1). Its conversation controller was ported to the team repository in [B8](https://github.com/shreyab05024/group-47-textile-recycling-coordinator/commit/d4b9db4), adapting the original dictionary store calls to the team's `Batch`, `OutputLot`, `Status`, and `BatchStore` interfaces. The Prayogshala workflow and several scenario ideas were also adapted from that repository. The team repository and its own commit history are the submission references.

## AI assistance

The original report draft disclosed Kiro assistance for compatibility rules, intents, UI, testing, evaluation, scripts, and report drafting. On the team repository, OpenAI Codex assisted with adapting the controller, supplier extraction and recovery, conversation and scenario tests, startup/evidence scripts, documentation, and this revised report draft. Representative requests asked for the controller to be integrated with the team store, for supplier intake to survive follow-up turns, and for the submission package to be checked against the Phase I rubric.

Shreya Acharya used Anthropic's Claude to draft the base layer (B1–B5: models, policy, store, configuration, interface notes and base-layer tests) and the coordinator changes B32–B36 (CI workflow, policy-file checks, audit-log reader, demo reset script and integration tests). Representative requests asked for the base classes to match the agreed interfaces, for the policy file to be checked with clear errors, and for an end-to-end test that compares chat replies with the saved records and audit log. She reviewed, ran and committed these changes.

Team members remain responsible for reviewing, explaining, and running their credited code. [The contribution matrix](../CONTRIBUTIONS.md) links the work to the repository history and describes the intended demonstrations. Test results, screenshots, and transcripts are from executed runs. [The evidence index](../evidence/README.md) identifies the environment and revision behind each result. Qwen through Ollama is an optional interpreter in the app and is distinct from the AI tools used to assist development.
