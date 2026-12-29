#!/bin/sh
set -eu
base=$(CDPATH='' cd "$(dirname "$0")" && pwd)
python_bin=${PYTHON:-python3}
"$python_bin" -IBS -Werror "$base/replay.py" "$@"
"$python_bin" -IBS -Werror "$base/tests.py"
