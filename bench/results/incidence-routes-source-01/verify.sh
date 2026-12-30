#!/bin/sh
set -eu
here=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
exec "${PYTHON:-python3.12}" -IBS -Werror "$here/verify.py" "$@"
