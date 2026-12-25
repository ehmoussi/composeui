#!/bin/bash
# Serve the app on the port PORT, with the decisions in the folder DATA.
set -euo pipefail
cd "$(dirname "$0")"
export DATA="${DATA:-$PWD/data}"
exec .venv/bin/uvicorn app:server --host 127.0.0.1 --port "${PORT:-8050}" --log-level warning
