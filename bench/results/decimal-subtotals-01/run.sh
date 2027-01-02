#!/bin/bash
set -eu
export RAYON_NUM_THREADS=1
for i in 0 1 2 3 4;do
 case $i in 0) modes=general;;1|4) modes="split totals";;*) modes="totals split";;esac
 for m in $modes;do
   /usr/bin/time -l "$1" "$m" --sums <samples.tsv >"$i-$m.csv" 2>"$i-$m.log"
 done
done
