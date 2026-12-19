#!/usr/bin/env bash
# Run from the repo root. Each process rebuilds optimizer statistics before warming up.
set -euo pipefail
dir=${1:?directory of .db snapshots and .nt sources}
out=${2:?new output directory}
blocks=${3:-5}
export RAYON_NUM_THREADS=${RAYON_NUM_THREADS:-4}
query=bench/profile/v4/queries/bi100
mkdir "$out"
for ((i=1;i<=blocks;i++)); do
    for case in bi low sparse fanout; do
        paths=("$query"/m002_p01_q3.rq)
        if [[ $case == bi ]]; then
            paths=("$query"/m00{0..3}_p01_q3.rq)
            if ((i % 2 == 0)); then paths=("$query"/m00{3..0}_p01_q3.rq); fi
        fi
        prefix=$out/$case-$i
        target/release/examples/weighted_count "$dir/$case.db" "$prefix" 4 "${paths[@]}" > "$prefix.csv" 2> "$prefix.trace"
        # Every timed sample was compared byte for byte with the baseline warm-up.
        for answer in "$prefix"/*.srj; do
            cmp "$answer" "$out/$case-1/${answer##*/}"
        done
    done
done
python3 bench/weighted_count/check_bsbm.py "$dir/bi.nt" "$out/bi-1"
for case in low sparse fanout; do
    python3 bench/weighted_count/generate.py "$case" "$dir/$case.nt" --check "$out/$case-1/m002_p01_q3.srj"
done
