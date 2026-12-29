#!/bin/sh
# Offline replay. Start with a trusted copy of this script and the root manifest.
set -eu
cd "$(dirname "$0")"
if [ "$#" -gt 1 ]; then
    echo "Usage: sh verify.sh [python3.12|python3.14]" >&2
    exit 2
fi
python_bin=${1:-${PYTHON:-python3.12}}
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
for script in evidence/synthetic/tests.py evidence/independent/tests.py test_replay.py; do
    "$python_bin" -IBS -Werror "$script"
done
"$python_bin" -IBS -Werror verify.py --full
