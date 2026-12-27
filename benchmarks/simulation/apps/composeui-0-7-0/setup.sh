#!/bin/bash
# Install the pinned packages in .venv, with Python 3.12.
set -euo pipefail
cd "$(dirname "$0")"
uv venv --clear --python 3.12 .venv
uv pip install --python .venv --requirement requirements.txt
.venv/bin/python -m compileall -q *.py
