#!/bin/sh
set -eu
umask 077
py=${PYTHON:-python3.12}
base=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
exec "$py" -IBS -Werror "$base/preflight.py" "$@"
