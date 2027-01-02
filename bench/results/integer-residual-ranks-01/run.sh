#!/bin/bash
set -eu
bin=$1
export RAYON_NUM_THREADS=1
for stride in 0 10000 100 2 1; do
 for trial in 1 2 3 4; do
   modes="split rank"
   if [ "$trial" = 2 ] || [ "$trial" = 3 ]; then modes="rank split"; fi
   for mode in $modes; do
     name=$stride-$trial-$mode
     /usr/bin/time -l "$bin" "$mode" 100000 "$stride" ${2:+"$2"} > "$name.csv" 2> "$name.log"
   done
 done
done
