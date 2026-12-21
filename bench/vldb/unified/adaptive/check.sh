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
python3 -B adaptive/audit.py
python3 -B -m unittest discover -s adaptive -p test_panel.py
