#!/bin/sh
# Run from a trusted copy. The verifier checks the complete inventory and data pins.
set -eu
cd "$(dirname "$0")"
if [ "$#" -gt 1 ]; then
    echo "Run sh verify.sh [python3.12|python3.14]" >&2
    exit 2
fi
python_bin=${1:-${PYTHON:-python3.12}}
"$python_bin" -IBS -Werror verify.py
"$python_bin" -IBS -Werror tests.py -q
