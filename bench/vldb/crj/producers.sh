#!/usr/bin/env bash
# Reproduce the support propagation and closed-path trials on an idle Linux machine.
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
for group in  supports closed;do
   limits=(--memory-mb 256 --cache-mb 128 --timeout 8)
   timed=(--warmups 1 --blocks 2 --runs 3)
   if [[ $group == supports ]];then
       python3 -B "$driver/workloads/supports.py" "$group" --sizes 8 64 129
       plans=(main disabled meeting support-scalar support-bits integrated)
   else
       python3 -B "$driver/workloads/closed_walks.py" "$group" --sizes 8 32 64
       plans=(main disabled meeting closed-domain closed-vertices closed-components integrated)
   fi
   "$base"/triplelight build-disk "$group/graph.nt" "$group/store" --build-external
   "$base"/triplelight verify "$group/store"
   cp "$group/manifest.json" "results/$group.json"
   for mode in ids http;do
      for phase in diagnostic timed;do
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
