#!/usr/bin/env bash
# Fresh private outputs include every external response, including any new failures.
set -euo pipefail
if [[ $# != 1 ]]; then echo "usage: bash $0 NEW_PRIVATE_DIRECTORY" >&2; exit 2; fi
mkdir -m 700 "$1"
work=$(cd "$1" && pwd -P)
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
suite=bench/vldb/yago
baseline=bench/results/system-yago-v3
ref=bench/vldb/sp2
mkdir "$work/java"
export RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
ox=(uv run --isolated --with pyoxigraph==0.5.13 python -B)
"${ox[@]}" "$suite/yago_graph.py" "$work/sources" "$work/panel" --fetch
cmp "$work/panel/manifest.json" bench/results/system-yago-v1/manifest.json
cp "$ref/pom.xml" "$work/java/"
mvn -q -f "$work/java/pom.xml" dependency:build-classpath -Dmdep.outputFile="$work/java/cp"
javac -J-XX:ActiveProcessorCount=1 -cp "$(cat "$work/java/cp")" -d "$work/java" "$ref/Sp2Reference.java"
output="$work/marker"
"${ox[@]}" "$suite/yago_scope.py" enroll "$work/panel" "$output"
for item in design.json queries.json protocol.json; do cmp "$output/$item" "$baseline/$item"; done
"${ox[@]}" "$suite/yago_scope.py" equations "$work/panel" "$output"
"${ox[@]}" "$suite/yago_family.py" reference "$work/panel" "$output" --java "$work/java"
"${ox[@]}" "$suite/yago_anchor.py" "$work/panel" "$output"
python3 -B "$suite/yago_marker_report.py" "$output" --save
(cd bench/vldb && python3 -B -m crj.twolabel.anchor_family "$output/split.jsonl")
for item in direct.json proof.jsonl manifest.json profiles.jsonl summary.json split.jsonl; do
    cmp "$output/$item" "$baseline/$item"
done
