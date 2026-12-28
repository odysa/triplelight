#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
"${PYTHON:-python3}" -IBS -Werror replay.py
"${PYTHON:-python3}" -IBS -Werror test_replay.py
"${PYTHON:-python3}" -IBS -Werror check_graphs.py
