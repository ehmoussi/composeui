#!/bin/sh
# Installs the app in .venv with uv, from an empty environment.
set -eu
cd "$(dirname "$0")"
uv venv --quiet --python 3.12 .venv
uv pip install --quiet --python .venv -r requirements.txt
