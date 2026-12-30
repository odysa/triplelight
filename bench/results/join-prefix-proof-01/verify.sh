#!/bin/sh
set -eu
cd "$(dirname "$0")"
PYTHON=${PYTHON:-python3}
scratch=$(mktemp -d)
trap 'rm -f "$scratch/basic" "$scratch/ranked" "$scratch/intervals" "$scratch/dense" "$scratch/ordinal" && rmdir "$scratch"' EXIT
"$PYTHON" -IBS -Werror check.py >"$scratch/basic"
cmp expected.jsonl "$scratch/basic"
"$PYTHON" -IBS -Werror rank_test.py >"$scratch/ranked"
cmp ranks.jsonl "$scratch/ranked"
"$PYTHON" -IBS -Werror interval_test.py >"$scratch/intervals"
cmp intervals.jsonl "$scratch/intervals"
"$PYTHON" -IBS -Werror ranges.py >"$scratch/dense"
cmp dense.json "$scratch/dense"
"$PYTHON" -IBS -Werror ordinal_test.py >"$scratch/ordinal"
cmp ordinal.jsonl "$scratch/ordinal"
echo 'Verified global, interval and single-address certificates'
