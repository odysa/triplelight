#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
prev=../embedded-bridge-transfer-01
python3 -B "$prev/check.py" >/dev/null
python3 -B prefix.py "$prev" | diff -u prefix.txt -
python3 -B analyze.py "$prev" direct direct,pilot,hybrid 3 | diff -u direct.txt -
python3 -B analyze.py "$prev" fences control,indexed 4 | diff -u fences.txt -
