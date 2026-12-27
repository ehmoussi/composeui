#!/bin/bash
# Serve the app on http://localhost:$PORT, 8000 by default.
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/python app.py --port "${PORT:-8000}"
