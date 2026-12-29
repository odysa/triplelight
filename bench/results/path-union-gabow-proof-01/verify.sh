#!/bin/sh
set -eu
here=$(CDPATH='' cd "$(dirname "$0")" && pwd)
exec "${PYTHON:-python3}" -IBS -Werror "$here/verify.py" "$@"
