#!/bin/sh
# No graph, Rust build, cache control or network access is needed.
set -eu
umask 077
cd "$(dirname "$0")"
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
py=${PYTHON:-python3}
"$py" -IBS -Werror replay.py "$work/result"
diff -r expected "$work/result"
"$py" -IBS -Werror test.py
"$py" -IBS -Werror feed/test_verify.py
