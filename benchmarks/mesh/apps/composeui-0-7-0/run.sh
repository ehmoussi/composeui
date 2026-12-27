#!/bin/bash
# Serve the page on http://localhost:$PORT
cd "$(dirname "$0")"
exec .venv/bin/python app.py --port "${PORT:-8000}"
