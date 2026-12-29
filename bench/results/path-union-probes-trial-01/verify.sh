#!/bin/sh
# For full local Git history and patch export use source.py separately.
set -eu
here=$(CDPATH='' cd "$(dirname "$0")" && pwd)
python_bin=${PYTHON:-python3}
"$python_bin" -IBS -Werror "$here/test_verify.py" "$@"
for pair in EJ EM; do
    "$python_bin" -IBS -Werror "$here/verify.py" "$pair" "$@"
done
