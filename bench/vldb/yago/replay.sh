#!/usr/bin/env bash
# Rebuild in an empty private directory. Never overwrite published receipts.
set -euo pipefail
if [[ $# != 1 ]]; then echo "usage: bash $0 NEW_PRIVATE_DIRECTORY" >&2; exit 2; fi
mkdir -m 700 "$1"
work=$(cd "$1" && pwd -P)
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
export RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
yago=bench/vldb/yago
reference=bench/vldb/sp2
baseline=bench/results/system-yago-v1
panel="$work/panel"
mkdir "$work/java"
ox=(uv run --isolated --with pyoxigraph==0.5.13 python -B)
"${ox[@]}" "$yago/yago_graph.py" "$work/sources" "$panel" --fetch
cmp "$panel/manifest.json" "$baseline/manifest.json"
cp "$reference/pom.xml" "$work/java/"
mvn -q -f "$work/java/pom.xml" dependency:build-classpath -Dmdep.outputFile="$work/java/cp"
javac -J-XX:ActiveProcessorCount=1 -cp "$(cat "$work/java/cp")" -d "$work/java" "$reference/Sp2Reference.java"
for scale in compact expanded; do
    "${ox[@]}" "$yago/yago_reference.py" "$panel" "$work/java" "$scale"
    "${ox[@]}" "$yago/yago_suite.py" "$panel" "$scale"
    "${ox[@]}" "$yago/yago_splits.py" "$panel" "$work/java" "$scale"
    for name in queries.json direct.json proof.jsonl; do
        cmp "$panel/$scale/$name" "$baseline/$scale/$name"
    done
done
"${ox[@]}" "$yago/yago_profile.py" "$panel"
"${ox[@]}" "$yago/yago_margin.py" "$panel"
cmp "$panel/rectangles.jsonl" "$baseline/rectangles.jsonl"
cmp "$panel/margins.jsonl" "$baseline/margins.jsonl"
