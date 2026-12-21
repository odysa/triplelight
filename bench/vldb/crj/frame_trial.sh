#!/usr/bin/env bash
# Run from an empty Linux directory containing a checkout of bench/vldb.
# Supply two directories, each containing triplelight and wdbench-ids.
set -euo pipefail
export RAYON_NUM_THREADS=4 PYTHONDONTWRITEBYTECODE=1
main=$1
candidate=$2
driver=bench/vldb/crj
mkdir results
python3 -B -m unittest discover -s "$driver/workloads" -p test_frames.py
python3 -B -m unittest discover -s "$driver" -p test_trials.py
python3 -B -m unittest discover -s "$driver" -p test_frame_metrics.py
cat /proc/sys/kernel/random/boot_id >results/boot
for bin in "$main" "$candidate"; do
    sha256sum "$bin"/{triplelight,wdbench-ids}
done >results/bins

python3 -B "$driver/workloads/generate.py" frames --split frames
"$main/triplelight" build-disk frames/graph.nt frames/store --build-external --parallel-load=1 --build-memory-mb=256
"$main/triplelight" verify frames/store
for cap in 1 32; do
    group=frames$cap
    cp frames/manifest.json "results/$group.json"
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
            python3 -Bu "$driver/trials.py" frames frames/store "$out" --main "$main" --release "$candidate" \
                --mode "$mode" --policies main disabled meeting frame-control frame-advance frame-range \
                frame-direct frame-meeting frame-packed frame-carry --memory-mb "$cap" --cache-mb 512 \
                --timeout 60 "${opts[@]}"
            python3 -B "$driver/check_trials.py" "$out" >"$out.json"
            if [[ "$phase" == diagnostic ]]; then
                python3 -B "$driver/frame_metrics.py" "$out" >"$out.frames.json"
            fi
        done
    done
done
cmp results/boot /proc/sys/kernel/random/boot_id
sha256sum -c results/bins
(cd results; sha256sum *.json */*.json* boot bins > CHECKSUMS)
