#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if (( $# > 2 )); then
    echo 'Usage: bash verify.sh [python3.12 [absolute-coarse-receipt-dir]]' >&2
    exit 2
fi
py=${1:-python3.12}
if command -v shasum >/dev/null; then
    shasum -a 256 -c SHA256SUMS
else
    sha256sum -c SHA256SUMS
fi
if (( $# == 2 )); then
    "$py" -IBS -Werror budget.py "$2" | cmp - budget.json
else
    "$py" -IBS -Werror budget.py | cmp - budget.json
fi
"$py" -IBS -Werror oracle.py | cmp - oracle.json
echo 'Checked the byte ledger, finite inverse walks, page controls and container geometry.'
