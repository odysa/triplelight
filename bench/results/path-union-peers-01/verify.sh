#!/usr/bin/env bash
# Resolve the packet without changing the interpretation of a relative --history.
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
exec "${PYTHON:-python3}" -IBS -Werror "$root/verify.py" "$@"
