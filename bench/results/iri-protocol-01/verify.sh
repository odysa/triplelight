#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
py="${PYTHON:-python3.12}"
"$py" -IBS -Werror verify.py "$@"
"$py" -IBS -Werror kit/tests.py
