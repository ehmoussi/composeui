#!/bin/sh
# Serves the app on $PORT, and keeps the decisions in $DATA. One process.
set -eu
cd "$(dirname "$0")"
mkdir -p "$DATA"
exec .venv/bin/python explorer.py --port "$PORT"
