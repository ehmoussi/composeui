#!/bin/bash
# Serve the app on $PORT. One process: a session lives in the memory of the process it joined.
set -euo pipefail
cd "$(dirname "$0")"
# a process computes one point at a time: NumPy needs no thread of its own
export OPENBLAS_NUM_THREADS=1
# `-m`, so that the worker processes do not import the `uvicorn` script, and the server with it
exec .venv/bin/python -m uvicorn main:app --port "${PORT:-8000}" --no-access-log
