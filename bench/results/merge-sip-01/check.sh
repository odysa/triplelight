#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
python3 -IBS -Werror test_pso_release.py
python3 -IBS -Werror reproduce/test_matched_pso.py
python3 -IBS -Werror reproduce/test_pso_session.py
python3 -IBS -Werror compare.py --check
