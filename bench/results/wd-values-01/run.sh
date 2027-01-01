#!/bin/bash
set -eu
bin=$1
sample=$2
out=$3
shift 3
mkdir "$out"
for mode in "$@"; do
  /usr/bin/time -l "$bin" "$mode" <"$sample" >"$out/$mode.csv" 2>"$out/$mode.txt"
done
