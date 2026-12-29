#!/bin/sh
set -eu
exec "${PYTHON:-python3}" -IBS -Werror "$(dirname "$0")/replay.py" --expand "$@"
