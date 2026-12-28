#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
runner="${PYTHON:-python3}"
"$runner" -IBS -Werror tests.py
"$runner" -IBS -Werror tiny/tiny.py | cmp - tiny/results.json
"$runner" -IBS -Werror tiny/arcs.py | cmp - tiny/arcs.json
"$runner" -IBS -Werror replay.py | cmp - report.json
echo 'Verified 40 repeated subscriptions, both cost certificates, encodings and controls.'
