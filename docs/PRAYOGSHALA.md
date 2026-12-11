# Run and verify on BITS Prayogshala

## Start the team app

1. Open the BITS Prayogshala dashboard, launch the Conversational AI lab, and open a JupyterLab terminal.
2. Clone the team repository and switch to the branch or tag you plan to demonstrate.

   ~~~bash
   git clone https://github.com/shreyab05024/group-47-textile-recycling-coordinator.git group47
   cd group47
   git rev-parse --short HEAD
   ~~~

3. Check Jupyter's proxy with `jupyter server extension list`. If `jupyter_server_proxy` is missing, install `jupyter-server-proxy` with pip **in the Python environment running JupyterLab**, enable it with `jupyter server extension enable --sys-prefix jupyter_server_proxy`, then restart JupyterLab using the lab's restart procedure. Keep the existing Jupyter authentication settings. Flask has its own virtual environment and does not load Jupyter extensions.
4. In a terminal, start Flask. The startup script creates `.venv`, installs the pinned Flask dependency, and uses the rule-based interpreter by default.

   ~~~bash
   mkdir -p evidence/logs
   set -o pipefail
   INTERPRETER=demo bash scripts/prayogshala_start.sh 2>&1 | tee evidence/logs/prayogshala-app.log
   ~~~

5. Replace `/lab` and anything after it in the JupyterLab URL with `/proxy/5179/`. Open that URL to access the chat. In a second terminal, `curl -fsS http://127.0.0.1:5179/health` should report `"status":"ok"`.

For intake, try `Register T101, 50 kg, supplier "Demo Mill P808".` and follow up with `100% cotton`. The supplier is optional. Quote names with spaces, or use a single-word supplier such as `supplier LoomWorks`.

## Capture evidence

Use a **fresh synthetic records file** for the scripted demonstration because it registers batches and creates a simulated lot. Stop the previous Flask process if it uses the same port. In the first terminal, set `BATCH_DATA_FILE` when starting Flask.

~~~bash
DEMO_DIR=$(mktemp -d)
BATCH_DATA_FILE="$DEMO_DIR/records.json" INTERPRETER=demo \
  bash scripts/prayogshala_start.sh 2>&1 | tee evidence/logs/prayogshala-app.log
~~~

From a second terminal, in the same checkout:

~~~bash
set -o pipefail
mkdir -p evidence/logs evidence/transcripts
(git rev-parse HEAD && .venv/bin/python --version && curl -fsS http://127.0.0.1:5179/health) \
  2>&1 | tee evidence/logs/prayogshala-environment.log
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q 2>&1 | tee evidence/logs/prayogshala-pytest.log
.venv/bin/python scripts/capture_prayogshala_run.py \
  --out evidence/transcripts/prayogshala-scenarios.md \
  2>&1 | tee evidence/logs/prayogshala-scenarios.log
~~~

Save screenshots of startup, the browser chat with the `/proxy/5179/` URL, the blocked mix, the pending approval followed by confirmation and trace, and the test output. Include the Prayogshala screenshots in the report. Capture the browser walkthrough with a separate fresh synthetic records file if you already ran the transcript script. Keep real operator data, credentials, and Jupyter access tokens out of the evidence.
