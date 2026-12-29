#!/bin/sh
set -eu
here=$(CDPATH='' cd "$(dirname "$0")" && pwd)
python_bin=${PYTHON:-python3}
"$python_bin" -IBS -Werror "$here/test_restore.py" "$@"
for pair in KG GH GE; do
    "$python_bin" -IBS -Werror "$here/verify.py" "$pair" "$@"
done
