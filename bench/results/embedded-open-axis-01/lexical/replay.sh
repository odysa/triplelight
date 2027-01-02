#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
d=$(cd "$(dirname "$0")" && pwd)
: "${HDT:?pinned Wikidata HDT}"
test "$(shasum -a256 "$HDT" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
test ! -e one.err && test ! -e one.tsv || exit 1
grep '^single_bgps/104[[:space:]]' hold.in >one.in
test "$(wc -l <one.in)" -eq 1
ARM=physical MIB=64 SLOTS=4096 DUMP=1 SECS=240 bash page.sh allfullboth wide4off128 bindings-1024 <one.in >one.tsv 2>one.err
clang++ -O3 -std=c++20 -I"$d/../../bridge-degree-residual-01" "$d/open.cpp" -o open
echo http://www.wikidata.org/prop/direct/P214 | ./open "$HDT" >reference.raw
sed -n 's/^binding //p' one.err | sort -S 256M >observed.sorted
sort -S 256M reference.raw >expected.sorted
test "$(wc -l <observed.sorted)" -eq 2682328
cmp expected.sorted observed.sorted
shasum -a256 expected.sorted observed.sorted | diff -u "$d/bags.sha256" -
diff -u <(cut -f1-4,8-10 "$d/one.tsv") <(cut -f1-4,8-10 one.tsv)
