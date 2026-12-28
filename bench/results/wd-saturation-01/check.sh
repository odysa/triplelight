#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
bash replay/check.sh
python3 -IBS -Werror analysis/derive.py replay/data/sessions.jsonl analysis/tables --check
python3 -IBS -Werror figure/sat_figure.py replay figure/sat8-primary.svg --check
python3 -IBS -Werror answers/check.py
python3 -IBS -Werror answers/test.py
