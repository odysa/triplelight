#!/usr/bin/env bash
set -euo pipefail
PYTHON=${PYTHON:-python3}
"$PYTHON" -IBS -Werror verify.py
"$PYTHON" -IBS -Werror historical/tests.py
"$PYTHON" -IBS -Werror revision5/tests.py
"$PYTHON" -IBS -Werror source/verify.py --receipts-only --release .
"$PYTHON" -IBS -Werror source/tests.py
"$PYTHON" -IBS -Werror billion/replay.py --installed
"$PYTHON" -IBS -Werror billion/tests.py -v
echo OK
