#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
rust=(rustc --edition=2021 -Dwarnings -Copt-level=1 -Ccodegen-units=1)
for target in main panel; do
    "${rust[@]}" --test "adaptive/$target.rs" -o "$out/test"
    "$out/test" --test-threads=1
done
"${rust[@]}" adaptive/conformance.rs -o "$out/check"
"$out/check"
"${rust[@]}" adaptive/panel.rs -o "$out/native"
python3 -B adaptive/diagnostics/native_check.py "$out/native" | cmp - adaptive/evidence/pipe-v42.jsonl
python3 -B adaptive/audit.py
python3 -B -m unittest discover -s adaptive -p 'test_*.py'
