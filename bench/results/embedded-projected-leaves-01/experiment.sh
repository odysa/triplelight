#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
: "${DEGREE_DIR:?set absolute directory of authenticated graph}"
export DEGREE_DIR
unset DUMP
unzip -q "$d/source.zip" page.sh
bash "$d/audit.sh"
SECS=120 python3 -B "$d/run.py" complete one-1024,short-1024,one-4096 3
SECS=2 python3 -B "$d/run.py" tight one-1024,short-1024,one-4096 3
