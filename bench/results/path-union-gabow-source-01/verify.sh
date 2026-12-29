#!/bin/sh
# Local source verification only. For exports use bridge.py.
set -eu
here=$(CDPATH='' cd "$(dirname "$0")" && pwd)
python_bin=${PYTHON:-python3}
"$python_bin" -IBS -Werror "$here/test_verify.py" "$@"
"$python_bin" -IBS -Werror "$here/bridge.py" "$@"
"$python_bin" -IBS -Werror "$here/capacity.py"
