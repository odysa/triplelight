#!/bin/bash
set -eu
out=$1
mkdir "$out"
for stride in 0 10000 100 2 1; do
  for mode in arena inline split; do
    /usr/bin/time -l target/release/examples/integer_range "$mode" 100000 "$stride" >"$out/$mode-$stride.csv" 2>"$out/$mode-$stride.txt"
  done
done
