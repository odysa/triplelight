#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
py=${PYTHON:-python3}
if [[ -n "${SOURCE:-}" ]]; then
    "$py" -IBS -Werror test_kit.py --repository "$SOURCE" -v
else
    "$py" -IBS -Werror test_kit.py -v
fi
"$py" -IBS -Werror test_panel.py -v
