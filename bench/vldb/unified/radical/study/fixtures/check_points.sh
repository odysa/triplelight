#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
rust=(rustc --edition=2021 -Dwarnings -Copt-level=1 -Ccodegen-units=1 -Coverflow-checks=on
      --cfg 'feature="footprint"' --cfg 'feature="stair-frontier"')
"${rust[@]}" study/stairs.rs -o "$out/stairs"
"$out/stairs" frontier | cmp - results/staircase/tiny-pair.tsv
"$out/stairs" frontier-buffer | cmp - results/staircase/tiny-buffer.tsv
rust+=(--cfg 'feature="orientation"' --cfg 'feature="placement"')
"${rust[@]}" --test study/points.rs -o "$out/test"
"$out/test" --test-threads=1
"${rust[@]}" study/points.rs -o "$out/points"
python3 -B study/fixtures/native_points.py "$out/points" | cmp - results/staircase/native-points.tsv

R=results/staircase
F=study/fixtures
python3 -B "$F/staircase.py" "$R/primary.jsonl" --sha256 890696cefcd112af0d0e9d21f8dcfb660c7eec876d465d160c2d441859fbdd23 | cmp - "$R/primary.txt"
python3 -B "$F/mixed.py" "$R/mixed.jsonl" --sha256 5701bb95091c743280a5cbd1d2282abe383192c955e7940046a77bc2d86fc99c | cmp - "$R/mixed.txt"
python3 -B "$F/slots.py" "$R/slots.jsonl" --sha256 95e25a05ab4c07d745779b2130151ec165be6ac0a70becc86d8474ce03c77a63 | cmp - "$R/slots.txt"
python3 -B "$F/transfer_points.py" "$R/point-transfer.jsonl" | cmp - "$R/point-transfer.txt"
for arm in sweep universal turn; do
    for graph in generated training; do
        python3 -B "$F/${arm}_points.py" "$R/$arm-$graph.jsonl" | cmp - "$R/$arm-$graph.txt"
    done
done
for graph in place-fresh place-structured window-controls window-unseen; do
    python3 -B "$F/${graph%%-*}_points.py" "$R/$graph.jsonl" | cmp - "$R/$graph.txt"
done
python3 -B "$F/window_cache.py" | cmp - "$R/window-cache.txt"
python3 -B "$F/answer_points.py" "$R/answers.jsonl" | cmp - "$R/answers.txt"
python3 -B "$F/turn_closure.py" | cmp - "$R/turn-closure.txt"
python3 -B "$F/directory_cut.py"
