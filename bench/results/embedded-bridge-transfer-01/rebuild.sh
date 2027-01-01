#!/usr/bin/env bash
# Recreate reference answers from a trusted local copy in a new output directory.
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
source_hdt=$1
test "${source_hdt:0:1}" = /
mkdir "$2"
cd "$2"
export LC_ALL=C
ref=$d/../bridge-degree-residual-01
test "$(shasum -a256 "$source_hdt" |cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
python3 -B "$d/patterns.py"
clang++ -O3 -std=c++20 -Wall -Wextra -Werror -I"$ref" "$d/reference.cpp" -o reference
clang++ -O3 -std=c++20 -Wall -Wextra -Werror "$ref/decode.cpp" -o decode
./reference "$source_hdt" <spec >oracle.tsv
mkdir scratch
while read -r name rest;do
    ./decode "$source_hdt" "$name.ans" |sort -S 96M -T scratch |shasum -a256 |awk -v k="$name" '{ print k,$1 }'
done <spec >oracle.sha256
cmp "$d/oracle.tsv" oracle.tsv
cmp "$d/oracle.sha256" oracle.sha256
