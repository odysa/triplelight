#!/usr/bin/env bash
# Independently compute the three constructed guard answers from the pinned HDT.
set -euo pipefail
ref=$(cd "$(dirname "$0")/../bridge-degree-residual-01" && pwd)
hdt=$1
test "${hdt:0:1}" = /
mkdir "$2"
cd "$2"
export LC_ALL=C
test "$(shasum -a256 "$hdt" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
for binary in project decode;do
    clang++ -O3 -std=c++20 -Wall -Wextra -Werror "$ref/$binary.cpp" -o "$binary"
done
rustc -O --edition 2024 "$ref/lift.rs" -o lift
p=http://www.wikidata.org/prop/direct
q=http://www.wikidata.org/entity
for pair in P27/Q30 P19/Q90 P106/Q82955; do
    g=${pair%/*}
    o=${pair#*/}
    printf 'guard/%s %s/P106 1 %s/%s 0 %s/%s 1 %s/P31 0 -\n' "$g" "$p" "$p" "$g" "$q" "$o" "$p" >>spec
    printf 'guard/%s\tSELECT ?x1 (COUNT(*) AS ?n) WHERE { ?x1 <%s/P106> ?x2 . ?x2 <%s/P31> ?x3 . ?x1 <%s/%s> <%s/%s> . } GROUP BY ?x1\n' "$g" "$p" "$p" "$p" "$g" "$q" "$o" >>guards.in
done
./project "$hdt" <spec
for g in P27 P19 P106;do
    ./lift "$g" >"$g.tsv"
    ./decode "$hdt" "$g.ans" | sort -S 96M -T . | shasum -a256 | awk -v g="$g" '{print g,$1}'
done
cmp P27.lift P19.lift
cmp P19.lift P106.lift
