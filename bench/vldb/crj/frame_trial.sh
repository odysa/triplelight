#!/usr/bin/env bash
# Run from an empty Linux directory containing a checkout of bench/vldb.
# Supply two directories, each containing triplelight and wdbench-ids.
# Pass "frontiers" as the third argument to isolate producer, discovery,
# membership and allocation choices on both matched graph families.
set -euo pipefail
export RAYON_NUM_THREADS=4 PYTHONDONTWRITEBYTECODE=1
main=$1
candidate=$2
driver=bench/vldb/crj
case "${3-frames}" in
    frames)
        suites=(frames)
        policies=(main disabled meeting frame-control frame-advance frame-range
                  frame-direct frame-meeting frame-packed frame-carry)
        ;;
    frontiers)
        suites=(frames frontiers)
        policies=(main disabled frame-control)
        for producer in frame-meeting frame-carry; do
            policies+=("$producer" "$producer"+{ordered,bracket,both,rank,limited,adaptive})
        done
        ;;
    *) echo "expected frames or frontiers" >&2; exit 2 ;;
esac
mkdir results
python3 -B -m unittest discover -s "$driver/workloads" -p test_frames.py
python3 -B -m unittest discover -s "$driver" -p test_trials.py
python3 -B -m unittest discover -s "$driver" -p test_frame_metrics.py
cat /proc/sys/kernel/random/boot_id >results/boot
for bin in "$main" "$candidate"; do
    sha256sum "$bin"/{triplelight,wdbench-ids}
done >results/bins

for suite in "${suites[@]}"; do
    python3 -B "$driver/workloads/generate.py" "$suite" --split "$suite"
    "$main/triplelight" build-disk "$suite/graph.nt" "$suite/store" --build-external --parallel-load=1 --build-memory-mb=256
    "$main/triplelight" verify "$suite/store"
    for cap in 1 32; do
        group=$suite$cap
        cp "$suite/manifest.json" "results/$group.json"
        for mode in ids http; do
            for phase in diagnostic timed; do
                if [[ "$cap" == 1 && "$phase" == timed ]]; then continue; fi
                cmp results/boot /proc/sys/kernel/random/boot_id
                out=results/$group-$mode-$phase
                echo "start $out $(date -u)"
                if [[ "$phase" == diagnostic ]]; then
                    opts=(--diagnostics)
                else
                    opts=(--warmups 1 --blocks 2 --runs 3)
                fi
                python3 -Bu "$driver/trials.py" "$suite" "$suite/store" "$out" --main "$main" --release "$candidate" \
                    --mode "$mode" --policies "${policies[@]}" --memory-mb "$cap" --cache-mb 512 \
                    --timeout 60 "${opts[@]}"
                python3 -B "$driver/check_trials.py" "$out" >"$out.json"
                if [[ "$phase" == diagnostic ]]; then
                    python3 -B "$driver/frame_metrics.py" "$out" >"$out.frames.json"
                fi
            done
        done
    done
done
cmp results/boot /proc/sys/kernel/random/boot_id
sha256sum -c results/bins
(cd results; sha256sum *.json */*.json* boot bins > CHECKSUMS)
