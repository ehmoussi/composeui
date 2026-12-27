#!/bin/bash
# Install the packages of the server and of the page, and build the page.
# Needs Python 3.12 and Node 24.
set -euo pipefail
cd "$(dirname "$0")"

if command -v uv >/dev/null; then
  uv venv --quiet --clear --python 3.12 .venv
  uv pip install --quiet --python .venv/bin/python --requirement requirements.txt
else
  python3.12 -m venv --clear .venv
  .venv/bin/pip install --quiet --requirement requirements.txt
fi

cd web
npm ci --no-audit --no-fund
npm run build
