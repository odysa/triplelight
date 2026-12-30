#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
exec "${PYTHON:-python3.12}" -IBS -Werror "$here/verify.py" "$@"
