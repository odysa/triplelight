#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
d=$(cd "$(dirname "$0")" && pwd)
: "${HDT:?pinned Wikidata HDT}"
test "$(shasum -a256 "$HDT" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
mkdir lexical-run
clang++ -O3 -std=c++20 -I"$d/../../bridge-degree-residual-01" "$d/open.cpp" -o lexical-run/open
for spec in 74.P161.1337601 122.P281.1836329 103.P213.1323072; do
    IFS=. read -r key property count <<< "$spec"
    path="lexical-run/$key"
    grep "^single_bgps/$key[[:space:]]" full.in >"$path.in"
    test "$(wc -l <"$path.in")" -eq 1
    ARM=defer MIB=16 SLOTS=4096 DUMP=1 SECS=240 bash page.sh allfullboth wide4off128 bindings-1024 <"$path.in" >"$path.tsv" 2>"$path.raw"
    sed '/^binding /d' "$path.raw" >"$path.err"
    echo "http://www.wikidata.org/prop/direct/$property" | lexical-run/open "$HDT" "$count" | sort -S 256M >"$path.expected"
    sed -n 's/^binding //p' "$path.raw" | sort -S 256M >"$path.observed"
    test "$(wc -l <"$path.observed")" -eq "$count"
    cmp "$path.expected" "$path.observed"
    shasum -a256 "$path.expected" "$path.observed" >>lexical-run/bags.sha256
    echo "$key matched $count"
done
