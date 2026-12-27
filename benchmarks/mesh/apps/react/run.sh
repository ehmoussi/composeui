#!/bin/bash
# Serve the page on the port PORT. One process: the sessions share the arrays in its memory.
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-access-log
