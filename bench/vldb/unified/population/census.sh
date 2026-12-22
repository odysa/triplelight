#!/usr/bin/env bash
# Supplement to unified-scale-01. Does not rebuild or modify the source graph.
set -euo pipefail
umask 077
feed=$1
store=$2
sample=$3
out=$4
script=$(dirname "$0")/population.py
[[ -x "$feed" && -d "$store" && -d "$sample" ]]
echo "777fe268db9de2c11245bb80d5a843608b8114020ab570cf734c243c15c62f4f  $feed" | sha256sum --quiet -c -
mkdir "$out"
for arm in spo pos; do
    echo "$arm start $(date -u +%FT%TZ)"
    "$feed" "$arm" "$store" 2>"$out/$arm.reader" |
        python3 -B "$script" "$arm" >"$out/$arm.json"
    echo "$arm finish $(date -u +%FT%TZ)"
done
echo "sample start $(date -u +%FT%TZ)"
python3 -B "$script" sample --image "$sample/runs/00-D-fixed/image" \
    <"$sample/source/rows.bin" >"$out/sample.json"
echo "sample finish $(date -u +%FT%TZ)"
python3 -B "$script" reconcile --root "$out" >"$out/summary.json"
