#!/usr/bin/env bash
# Run in a fresh directory containing the audit pages binary and
# the same full.in and four auxiliary files as the measured panels.
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
: "${HDT:?absolute HDT path}" "${DEGREE_DIR:?absolute degree path}"
test "$(shasum -a 256 "$HDT" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
clang++ -O3 -std=c++20 -I"$d/../../bridge-degree-residual-01" "$d/oracle.cpp" -o oracle
clang++ -O3 -std=c++20 "$d/compare.cpp" -o compare
./oracle "$HDT"
unzip -p "$d/../source.zip" final/page.sh >page.sh
grep -E '^multiple_bgps/13[78][[:space:]]' full.in >audit.in
ARM=grow CACHE=split MIB=16 SECS=300 SLOTS=reuse8 bash page.sh allfullboth wide4off128 bindings-1024 <audit.in >audit.tsv 2>audit.err
diff -u <(cut -f1,3,4,9,10 "$d/audit.tsv") <(cut -f1,3,4,9,10 audit.tsv)
./compare | diff -u "$d/matching.log" -
