#!/bin/bash
# Install the app's packages in .venv, with Python 3.12
set -e
cd "$(dirname "$0")"
uv venv --clear --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
