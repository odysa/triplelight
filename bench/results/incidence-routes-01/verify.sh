#!/bin/sh
set -eu
exec "${PYTHON:-python3}" -IBS -Werror "$(dirname "$0")/verify.py" "$@"
