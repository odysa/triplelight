#!/usr/bin/env bash
# Execute in a fresh directory with group.sh, groups.in and measured pages.
set -euo pipefail
export LC_ALL=C
d=$(cd "$(dirname "$0")" && pwd)
: "${HDT:?pinned input}" "${RESULTS:?bench/results path}"
test "$(shasum -a256 "$HDT"|cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
mkdir out
clang++ -std=c++20 -O3 -I"$RESULTS/bridge-degree-residual-01" "$d/groups.cpp" -o out/oracle
(cd out; ./oracle "$HDT")
grep -E '^multiple_bgps/(512|513|595|596)[[:space:]]' groups.in >audit.in
sed 's/PAGE_MODE=ids/PAGE_MODE=audit/' group.sh >audit.sh
# Audit one query at a time. Keep the peak disk footprint below two full copies
# of the output panel. Only remove intermediates created inside the new out/.
while IFS=$'\t' read -r key q; do
  id=${key##*/}
  printf '%s\t%s\n' "$key" "$q" | ARM=grow ROWS=word MIB=16 SECS=2 SLOTS=4096 bash audit.sh allfullboth wide4off128 bindings-1024 >"out/$id.run" 2>>audit.err
  if [[ ! -e audit.tsv ]]; then head -1 "out/$id.run" >audit.tsv; fi
  tail -n +2 "out/$id.run" >>audit.tsv
  (
    cd out
    for ext in ref tsv; do
      sort -S 192M "$id.$ext" >"$id.$ext.sorted"
      shasum -a256 "$id.$ext.sorted" >>../bags.sha256
    done
    cmp "$id.ref.sorted" "$id.tsv.sorted"
    rm "$id.ref.sorted" "$id.tsv.sorted" "$id.ref" "$id.tsv"
  )
done <audit.in
