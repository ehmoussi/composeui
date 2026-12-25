#!/bin/bash
# Measure the reference app several times: how far to trust the times of a machine.
#
#     ./trial.sh OUTPUT [LOCK]      LOCK: a file to hold during each part, on a shared machine
set -u
cd "$(dirname "$0")"
mkdir -p "$1"
output=$(cd "$1" && pwd)
hold() { if [ -n "${LOCK:-}" ]; then flock "$LOCK" "$@"; else "$@"; fi; }
LOCK=${2:-}
part() { echo "# $(date +%T) $*"; hold timeout 420 uv run measure.py "$@" --app apps/witness --output "$output" \
    > "$output/last.log" 2>&1 || { echo "FAILED"; tail -n 15 "$output/last.log"; }; }
nproc; grep -m1 "model name" /proc/cpuinfo; free -g | sed -n 2p; head -n 1 /proc/stat
part floor
part prepare
for _ in 1 2 3 4 5; do part page --only drag release point keys; done
part floor
if [ "$(nproc)" -ge 8 ]; then part load --users 10; fi
head -n 1 /proc/stat; uptime
uv run summary.py "$output/results.jsonl"
