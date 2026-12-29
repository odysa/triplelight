#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python=${PYTHON:-python3.12}
"$python" -IBS -Werror verify.py "$@"
"$python" -IBS -Werror tests.py "$@"
