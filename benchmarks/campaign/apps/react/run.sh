#!/bin/bash
# One process: the pages of a team are told of its decisions from the memory of the server.
set -euo pipefail
cd "$(dirname "$0")"
# The connections stay open between two curves, or the next one would pay for a new connection.
exec .venv/bin/uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 \
    --timeout-keep-alive 300 --timeout-graceful-shutdown 2 \
    --ws-per-message-deflate false --no-access-log
