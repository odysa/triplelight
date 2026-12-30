#!/bin/sh
# With a local repository, also verify all six reconstructed trees.
set -eu
umask 077
if [ "$#" -gt 1 ]; then
    echo 'usage: sh verify.sh [LOCAL_REPOSITORY]' >&2
    exit 2
fi
if [ "$#" = 1 ]; then
    repo=$(CDPATH='' cd "$1" && pwd -P)
fi
cd "$(dirname "$0")"
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
py=${PYTHON:-python3}
"$py" -IBS -Werror tests.py
if [ "$#" = 1 ]; then
    "$py" -IBS -Werror restore.py "$repo" verify
fi
