#!/bin/sh
# Standard-library replay, including fixture validation and negative controls.
set -eu
base=$(CDPATH='' cd "$(dirname "$0")" && pwd)
python_bin=${PYTHON:-python3}
"$python_bin" -IBS -Werror "$base/verify.py" "$@"
"$python_bin" -IBS -Werror "$base/test_replay.py"
"$python_bin" -IBS -Werror "$base/kit/tests.py"
