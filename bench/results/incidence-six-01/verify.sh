#!/bin/sh
# Offline replay. Does not open graph data or launch workers.
set -eu
umask 077
cd "$(dirname "$0")"
prior=${PRIOR:-../incidence-billion-01}
py=${PYTHON:-python3}
shasum -a 256 -c SHA256SUMS
"$py" -IBS -Werror test.py "$prior"
if [ "$#" = 1 ] && [ "$1" = "--sources" ]; then
    echo 'Only source commitments and synthetic receipts checked.'
    exit 0
fi
[ "$#" = 0 ] || { echo "usage: sh verify.sh [--sources]" >&2; exit 2; }
"$py" -IBS -Werror audit.py --prior "$prior"
