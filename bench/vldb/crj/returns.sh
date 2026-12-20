#!/usr/bin/env bash
# Reproduce the return, adaptive and bounded trials on an idle Linux machine.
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
sha256sum "$base"/{triplelight,wdbench-ids} "$candidate"/{triplelight,wdbench-ids,crj-graph} >results/bins
for group in held returns bounded;do
   limits=(--memory-mb 256 --cache-mb 128 --timeout 8)
   timed=(--warmups 1 --blocks 2 --runs 3)
   if [[ $group == held ]];then
       python3 -B "$driver/workloads/generate.py" "$group" --split held
       plans=(main disabled forward reverse heuristic independent paired meeting meeting_filter diagonal-prune auto)
   elif [[ $group == returns ]];then
       python3 -B "$driver/workloads/returns.py" "$group" --sizes 31 127 511
       plans=(main disabled meeting diagonal-base diagonal-walk diagonal-cut diagonal-both diagonal-prune auto)
   else
       python3 -B "$driver/workloads/products.py" "$group" --sizes 13 32 64 128
       plans=(main disabled retire retire@2 retire@5 retire+@5 hub@5 hub+@5 two@5 two+@5 two_matched auto)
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
for kind in restart retirement;do
    control=()
    if [[ $kind == retirement ]];then control=(--strip-retire);fi
    python3 -B "$driver/replay_products.py" "oracle-$kind" "results/$kind.json" --release "$candidate" --revision f30cb0c84c79a76849c5363f67652616b8f6b31c --families common decoy split negative inverse diagonal skew transposed replay --sizes 13 --strip 4 --policies retire hub two "${control[@]}"
done
cmp results/boot /proc/sys/kernel/random/boot_id
sha256sum -c results/bins
(cd results;sha256sum *.json */*.json* boot bins > CHECKSUMS)
