#!/bin/bash
set -eu
bin=$1
sample=$2
out=$3
shift 3
mkdir "$out"
for mode in "$@";do
  /usr/bin/time -l "$bin" "$mode" --stars "$(dirname "$0")/queries.tsv" <"$sample" >"$out/$mode.tsv" 2>"$out/$mode.txt"
done
