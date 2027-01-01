#!/bin/bash
set -eu
root=$1
first=$2
second=$3
for trial in 1 2 3 4; do
  mkdir -p "$root/$trial"/{v1,v2}
  for stride in 0 10000 100 2 1; do
    for mode in arena inline split; do
      order="v1 v2"
      if ((trial%2==0)); then order="v2 v1";fi
      for v in $order;do
        bin="$first"
        if [ "$v" = "v2" ];then bin="$second";fi
        dest="$root/$trial/$v/$mode-$stride"
        /usr/bin/time -l "$bin" "$mode" 100000 "$stride" >"$dest.csv" 2>"$dest.txt"
      done
    done
  done
done
