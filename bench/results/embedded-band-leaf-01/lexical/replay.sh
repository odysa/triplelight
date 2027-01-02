#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
d=$(cd "$(dirname "$0")" && pwd)
: "${HDT:?pinned Wikidata HDT}"
test "$(shasum -a256 "$HDT"|cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
mkdir lexical
clang++ -O3 -std=c++20 -I"$d/../../bridge-degree-residual-01" "$d/stars.cpp" -o lexical/stars
lexical/stars "$HDT" 2>lexical/counts.txt | sort -S 192M >lexical/reference
grep '^multiple_bgps/283[[:space:]]' hot.in >lexical/check.in
ARM=demand TRACE=1 MIB=16 SLOTS=4096 DUMP=1 SECS=240 bash page.sh allfullboth wide4off128 bindings-1024 <lexical/check.in >lexical/check.tsv 2>lexical/check.raw
sed '/^binding /d' lexical/check.raw >lexical/check.err
sed -n 's/^binding //p' lexical/check.raw | sort -S 192M >lexical/result
cmp lexical/reference lexical/result
shasum -a256 lexical/reference lexical/result >lexical/bags.sha256
