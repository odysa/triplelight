#!/usr/bin/env bash
# Consume the immutable public panel and create one new local replay.
set -euo pipefail
if [[ $# != 2 ]]; then echo "usage: bash $0 EXISTING_YAGO_PANEL NEW_OUTPUT" >&2; exit 2; fi
panel=$(cd "$1" && pwd -P)
output=$(python3 -c 'from pathlib import Path
import sys
print(Path(sys.argv[1]).resolve())' "$2")
test ! -e "$output"
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
suite=bench/vldb/yago
receipts=bench/results/system-yago-v4
export RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
cmp "$panel/manifest.json" bench/results/system-yago-v1/manifest.json
uv run --isolated --with pyoxigraph==0.5.13 python -B "$suite/yago_credit.py" "$panel" "$output"
(cd bench/vldb/crj && python3 -B -m oracle.credit_bound "$output/bound.jsonl")
python3 -B "$suite/yago_credit_report.py" "$output" --save
for item in credit.jsonl bound.jsonl rates.json summary.json; do
    cmp "$output/$item" "$receipts/$item"
done
