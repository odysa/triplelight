#!/bin/sh
set -eu
here=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
(
    cd "$here"
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum -c SHA256SUMS
    else
        shasum -a 256 -c SHA256SUMS
    fi
)
"${PYTHON:-python3}" -IBS -Werror "$here/tests.py"
exec "${PYTHON:-python3}" -IBS -Werror "$here/verify.py" "$@"
