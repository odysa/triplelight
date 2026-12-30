#!/bin/sh
# Offline replay only. A sibling comparison can be requested explicitly.
set -eu
cd "$(dirname "$0")"
if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 -c SHA256SUMS
else
    sha256sum -c SHA256SUMS
fi
py=${PYTHON:-python3}
"$py" -IBS -Werror tests.py
if [ "$#" -gt 0 ]; then
    "$py" -IBS -Werror audit.py --references "$1" > /dev/null
elif [ -f ../incidence-billion-01/pins.json ]; then
    "$py" -IBS -Werror audit.py --references .. > /dev/null
fi
echo 'Verified both attempt receipts, construction clocks, resources, PSO and POS.'
