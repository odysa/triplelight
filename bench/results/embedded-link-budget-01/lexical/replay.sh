#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
: "${HDT:?absolute HDT path}" "${DEGREE_DIR:?absolute degree path}"
test "$(shasum -a 256 "$HDT" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
clang++ -O3 -std=c++20 -I"$d/../../bridge-degree-residual-01" "$d/oracle.cpp" -o oracle
clang++ -O3 -std=c++20 "$d/compare.cpp" -o compare
./oracle "$HDT" | diff -u "$d/oracle.log" -
unzip -p "$d/../source.zip" route/page.sh >page.sh
grep -E '^multiple_bgps/168[[:space:]]' full.in >audit.in
ARM=grow CACHE=compact SHORT=1024 MIB=16 SECS=180 SLOTS=demand GUARDED=1 ROUTE=repeat bash page.sh allfullboth wide4off128 bindings-1024 <audit.in >audit.tsv 2>audit.err
diff -u <(cut -f1,3,4,9,10 "$d/audit.tsv") <(cut -f1,3,4,9,10 audit.tsv)
./compare | diff -u "$d/matching.log" -
