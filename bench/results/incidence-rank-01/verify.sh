#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
if command -v sha256sum >/dev/null 2>&1
then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
exec "${PYTHON:-python3}" -IBS -Werror test_study.py "$@"
