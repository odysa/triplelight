#!/bin/sh
set -eu
base=$(CDPATH='' cd "$(dirname "$0")" && pwd)
python_bin=${PYTHON:-python3}
for variant in H E; do
    "$python_bin" -IBS -Werror "$base/verify.py" "$variant" --tests "$@"
done
"$python_bin" -IBS -Werror "$base/test_endpoint.py"
