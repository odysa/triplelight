#!/bin/sh
# A fresh interpreter isolates each restored driver.
set -eu
base=$(CDPATH='' cd "$(dirname "$0")" && pwd)
python_bin=${PYTHON:-python3}
for candidate in H E; do
    "$python_bin" -IBS -Werror "$base/verify.py" "$candidate" "$@"
done
