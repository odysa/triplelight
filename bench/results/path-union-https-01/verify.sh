#!/bin/sh
# The calibrated drivers share unqualified module names. Use a fresh interpreter for each.
set -eu
base=$(CDPATH='' cd "$(dirname "$0")" && pwd)
py=${PYTHON:-python3}
for x in KG GH GE; do
    "$py" -IBS -Werror "$base/verify.py" "$x" "$@"
done
"$py" -IBS -Werror "$base/display.py"
