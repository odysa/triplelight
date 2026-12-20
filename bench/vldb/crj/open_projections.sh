#!/usr/bin/env bash
# Reproduce the open path projections trials on an idle Linux machine.
# Arguments are directories of pinned binaries and a fresh scratch path.
set -euo pipefail
umask 077
export RAYON_NUM_THREADS=4 PYTHONDONTWRITEBYTECODE=1
base=$(realpath "${1:?baseline bin directory}")
candidate=$(realpath "${2:?candidate bin directory}")
driver=$(cd "$(dirname "$0")" && pwd)
mkdir "${3:?new private scratch directory}"
cd "$3"
mkdir results
cat /proc/sys/kernel/random/boot_id >results/boot
sha256sum "$base"/{triplelight,wdbench-ids} "$candidate"/{triplelight,wdbench-ids} >results/bins
for group in default1 default8 pressure1 pressure8;do
   cap=${group: -1}
   limits=(--memory-mb "$cap" --cache-mb 512 --timeout 60)
   timed=(--warmups 1 --blocks 2 --runs 3)
   plans=(main disabled open-witness open-overlap open-count open-pivot open-lazy open-compact)
   if [[ $group = default* ]];then
       python3 -B "$driver/workloads/open_counts.py" "$group" --sizes 16 192 --fanout 3
   else
       python3 -B "$driver/workloads/open_counts.py" "$group" --sizes 32768 --fanout 3 --families leaf domain overlap split chain --directions forward
   fi
   "$base"/triplelight build-disk "$group/graph.nt" "$group/store" --build-external --parallel-load=1 --build-memory-mb=256
   "$base"/triplelight verify "$group/store"
   cp "$group/manifest.json" "results/$group.json"
   for mode in ids http;do
      for phase in diagnostic timed;do
          if [[ "$group" == default1 && "$phase" == timed ]];then continue;fi
          if [[ "$phase" == diagnostic ]];then opts=(--diagnostics);else opts=("${timed[@]}");fi
          cmp results/boot /proc/sys/kernel/random/boot_id
          output="results/$group-$mode-$phase"
          echo "start $output $(date -u)"
          python3 -Bu "$driver/trials.py" "$group" "$group/store" "$output" --main "$base" --release "$candidate" --mode "$mode" --policies "${plans[@]}" "${opts[@]}" "${limits[@]}"
          python3 -B "$driver/check_trials.py" "$output" >"$output.json"
      done
   done
done
cmp results/boot /proc/sys/kernel/random/boot_id
sha256sum -c results/bins
(cd results;sha256sum *.json */*.json* boot bins > CHECKSUMS)
