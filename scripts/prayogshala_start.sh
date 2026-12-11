#!/usr/bin/env bash
# Start Flask from the project directory in a Prayogshala terminal.
set -euo pipefail

cd -- "$(dirname -- "$0")/.."

if [[ ! -x .venv/bin/python ]]; then
    "${PYTHON:-python3}" -m venv .venv
fi

.venv/bin/python --version
.venv/bin/python -m pip --disable-pip-version-check install -r requirements.txt

export HOST="${HOST:-127.0.0.1}"
export PORT="${PORT:-5179}"
export INTERPRETER="${INTERPRETER:-demo}"

printf 'Flask: http://%s:%s/ (%s interpreter)\n' "$HOST" "$PORT" "$INTERPRETER"
printf 'Prayogshala: replace /lab in the JupyterLab URL with /proxy/%s/\n' "$PORT"
exec .venv/bin/python app.py
