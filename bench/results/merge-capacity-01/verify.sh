#!/bin/sh
set -eu
cd "$(dirname "$0")"
interpreter=${PYTHON:-python3.12}
"$interpreter" -IBS -Werror verify.py --tests "$@"
"$interpreter" -IBS -Werror acquire/tests.py
