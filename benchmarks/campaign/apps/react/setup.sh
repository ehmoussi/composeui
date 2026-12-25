#!/bin/bash
# Install and build everything, with the `uv`, `node` and `npm` of the PATH.
set -euo pipefail
cd "$(dirname "$0")"
uv venv --python 3.12 --clear .venv
uv pip install --python .venv --requirement requirements.txt
cd frontend
npm ci
npm run build
