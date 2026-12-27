#!/bin/bash
# Install the packages and build the page. It needs uv, or Python 3.12, and Node 24.
set -euo pipefail
cd "$(dirname "$0")"
if command -v uv >/dev/null; then
    uv venv --clear --python 3.12 .venv
    uv pip install --python .venv --requirement requirements.txt
else
    python3.12 -m venv --clear .venv
    .venv/bin/pip install --requirement requirements.txt
fi
cd frontend
npm ci --no-audit --no-fund
npm run build
