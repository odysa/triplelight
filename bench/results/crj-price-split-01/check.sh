#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
node check.mjs | diff -u expected.json -
node witness.mjs | python3 -IBS -Werror audit.py
