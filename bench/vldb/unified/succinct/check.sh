#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
rust=(rustc --edition=2021 -Dwarnings -Copt-level=1 -Ccodegen-units=1)
for target in main; do
    "${rust[@]}" --test "succinct/$target.rs" -o "$out/test"
    "$out/test" --test-threads=1
done
"${rust[@]}" succinct/conformance.rs -o "$out/check"
"$out/check"
cd succinct
python3 -B evidence.py
python3 -B build_panel.py
python3 -B reverse_panel.py --study frontier-a17-forward
python3 -B -m unittest test_cover_score
for study in a28 a31 a34 a36; do
    python3 -B transport_panel.py --study "$study"
done
python3 -B -m unittest test_transport_panel
for selector in mask cached walk pull table; do
    TL_SUCCINCT_SWEEP=all TL_SUCCINCT_ROUTE=fan TL_SUCCINCT_POS=compact \
        TL_SUCCINCT_SPILL=pair TL_SUCCINCT_TILE=off TL_SUCCINCT_STEP=cursor TL_SUCCINCT_OWNERS=off TL_SUCCINCT_SELECT="$selector" "$out/check"
done
TL_SUCCINCT_SWEEP=all TL_SUCCINCT_TILE=17 TL_SUCCINCT_OWNERS=gaps \
    TL_SUCCINCT_STEP=table "$out/check"
