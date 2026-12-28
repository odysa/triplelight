#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
runner="${PYTHON:-python3}"
"$runner" -IBS -Werror audit.py | cmp - cases.json
"$runner" -IBS -Werror limits.py | cmp - streams.json
"$runner" -IBS -Werror prices.py | cmp - prices.json
(
    for script in verify/check.py verify/streams.py verify/grid.py; do
        "$runner" -IBS -Werror "$script"
    done
) | cmp - verification.txt
echo 'Verified balance transitions, exact costs, price corrections and independent replays.'
