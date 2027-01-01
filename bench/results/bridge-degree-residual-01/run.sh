#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
hdt=$1
out=$2
test "${hdt:0:1}" = /
test "$(shasum -a256 "$hdt" |cut -c1-64)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
mkdir "$out"
cd "$out"
mkdir second
for exe in project decode; do
    clang++ -O3 -std=c++20 -Wall -Wextra -Werror "$d/$exe.cpp" -o "$exe"
done
# Three fixed workload specifications. The projector accepts only trusted inputs.
p=http://www.wikidata.org/prop/direct
q=http://www.wikidata.org/entity/Q5
./project "$hdt" <<EOF
multiple_bgps/151 $p/P106 1 $p/P31 0 $q 1 $p/P31 0 -
multiple_bgps/435 $p/P19 1 $p/P31 0 $q 1 $p/P625 0 -
multiple_bgps/144 $p/P19 1 $p/P106 0 - 1 $p/P625 0 -
EOF
cp "$d/lift.rs" .
patch -s lift.rs <"$d/first.patch"
rustc -O --edition 2024 lift.rs -o first
rustc -O --edition 2024 "$d/lift.rs" -o second/lift
for k in 151 435 144;do
    ./first "$k" >"$k.tsv"
    ln -s "../$k.bin" "second/$k.bin"
    (cd second && ./lift "$k" >"$k.tsv")
    cmp "$k.ans" "second/$k.ans"
    ./decode "$hdt" "$k.ans" | LC_ALL=C sort -S 96M -T . | shasum -a256 >"$k.digest"
    cmp "$k.digest" "$d/first/$k.digest"
done
cmp second/435.lift second/144.lift
shasum -a256 -c "$d/derived.sha256"
