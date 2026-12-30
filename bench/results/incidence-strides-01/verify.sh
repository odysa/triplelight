#!/bin/sh
set -eu
here=$(cd "$(dirname "$0")" && pwd -P)
if [ "${1:-}" = "--history" ]; then
    TRIPLELIGHT_RESULTS=$(cd "$2" && pwd -P)
    export TRIPLELIGHT_RESULTS
    shift 2
fi
exec "${PYTHON:-python3}" -IBS -Werror "$here/audit.py" --test "$@"
