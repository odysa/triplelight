#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -n "$(command -v sha256sum)" ]; then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
"${PYTHON:-python3}" -IBS -Werror verify.py
"${PYTHON:-python3}" -IBS -Werror tests.py
