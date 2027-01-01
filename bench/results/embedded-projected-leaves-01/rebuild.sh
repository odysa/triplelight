#!/usr/bin/env bash
# Run from an empty working directory. Use trusted, pinned input.
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
sha=d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
test "$(shasum -a 256 "$1" | cut -d' ' -f1)" = "$sha"
mkdir scratch
python3 -B "$d/roster.py" "$2"
clang++ -O3 -std=c++20 -I"$d/../bridge-degree-residual-01" "$d/oracle.cpp" -o oracle
./oracle "$1" > counts
cmp counts "$d/counts"
for k in 151 435;do
    LC_ALL=C sort -S 96M -T scratch "$k.ref" | shasum -a 256 | cut -d' ' -f1 > "$k.ref.sha"
    cmp "$k.ref.sha" "$d/$k.ref.sha"
done
