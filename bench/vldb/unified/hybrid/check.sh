#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
compile=(rustc --edition=2021 --cfg 'feature="fiber"' -Dwarnings -Copt-level=1)
"${compile[@]}" --test hybrid/check.rs -o "$out/test"
"${compile[@]}" hybrid/check.rs -o "$out/check"
"${compile[@]}" hybrid/sizes.rs -o "$out/sizes"
for mode in owners aliases bounded; do
    export TL_SUCCINCT_CUTS=span TL_FIBER_WALK=both TL_FIBER_GAP="$mode"
    "$out/test" --test-threads=1
    "$out/check"
done
