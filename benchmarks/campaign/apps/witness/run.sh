#!/bin/sh
# Starts the reference app: it is not compared, it says how far to trust `measure.py`.
set -eu
exec uv run "$(dirname "$0")/../../witness.py"
