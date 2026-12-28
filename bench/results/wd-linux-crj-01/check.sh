#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
run() { python3 -IBS -Werror "$@"; }
run test_replay.py
run secondary/check.py ../wd-hdt-witness/supplement.json \
  ../wd-hdt-pairs/registration.json ../wd-hdt-witness/registration.json
run replay.py | run figure.py | cmp - wdbench-full.svg
run tables.py | cmp - RESULTS.md
run tables.py --tsv | awk -F '\t' 'NF != 11 { bad = 1 } END { exit (bad || NR != 15949) }'
run window_qa.py >/dev/null
printf '%s\n' 'Replayed 16,620 assignments and verified the archived score, figure and tables.'
