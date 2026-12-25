#!/bin/bash
# Install the pinned packages in `.venv`.
set -euo pipefail
cd "$(dirname "$0")"
uv venv --python 3.12 --clear .venv
uv pip sync --python .venv requirements.txt
