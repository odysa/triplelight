#!/usr/bin/env bash
# Reconstruct in a private directory, leaving every fresh response in place.
set -euo pipefail
if [[ $# != 1 ]]; then echo "usage: bash $0 NEW_PRIVATE_DIRECTORY" >&2; exit 2; fi
mkdir -m 700 "$1"
work=$(cd "$1" && pwd -P)
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
suite=bench/vldb/yago
baseline=bench/results/system-yago-v2
ref=bench/vldb/sp2
pin=6970eab1b94a4c56be38da709698a2d6f0930c3f
mkdir "$work/java" "$work/src" "$work/base" "$work/native"
export RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
ox=(uv run --isolated --with pyoxigraph==0.5.13 python -B)
"${ox[@]}" "$suite/yago_graph.py" "$work/sources" "$work/panel" --fetch
cmp "$work/panel/manifest.json" bench/results/system-yago-v1/manifest.json
cp "$ref/pom.xml" "$work/java/"
mvn -q -f "$work/java/pom.xml" dependency:build-classpath -Dmdep.outputFile="$work/java/cp"
javac -J-XX:ActiveProcessorCount=1 -cp "$(cat "$work/java/cp")" -d "$work/java" "$ref/Sp2Reference.java"
for family in family1 family2; do
    selection=(--java "$work/java")
    if [[ $family == family2 ]]; then selection+=(--siblings); fi
    for stage in prepare reference profile; do
        "${ox[@]}" "$suite/yago_family.py" "$stage" "$work/panel" "$work/$family" \
            "${selection[@]}"
    done
    for item in design.json queries.json direct.json proof.jsonl rectangles.jsonl; do
        cmp "$work/$family/$item" "$baseline/$family/$item"
    done
done
"${ox[@]}" "$suite/yago_sweep.py" "$work/panel" "$work/family2"
for item in sweep.jsonl exhaustive.json; do
    cmp "$work/family2/$item" "$baseline/family2/$item"
done

# The release came from an earlier revision than the benchmark harness.
git archive "$pin" Cargo.lock Cargo.toml README.md rust-toolchain.toml src crates vendor bench/vldb/wdbench |
    tar -xf - -C "$work/src"
(
    cd "$work/src"
    export CARGO_TARGET_DIR="$work/target" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
    unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS
    cargo +1.100.0 build --locked --release --bin triplelight --features server
    cp "$work/target/release/triplelight" "$work/native/"
    cd bench/vldb/wdbench
    cargo +1.100.0 build --locked --release --features owned --bin wdbench-ids --bin wdbench-owned
    cp "$work/target/release/"wdbench-{ids,owned} "$work/native/"
    cargo +1.100.0 build --locked --release --features runtime-probe --bin wdbench-ids
    cp "$work/target/release/wdbench-ids" "$work/native/wdbench-probe"
    cd "$work/native"
    printf '%s\n' "$pin" > revision
    shasum -a 256 revision triplelight wdbench-{ids,owned,probe} > checksums
    cd "$work/base"
    ln "$work/panel/compact.nt" graph.nt
    "$work/native/triplelight" build-disk graph.nt db --build-external --parallel-load=1 --build-memory-mb=256
)
for family in family1 family2; do
    python3 -B "$suite/yago_native.py" "$work/$family" "$work/native" "$work/base" "$work/native-$family"
done
python3 -B "$suite/yago_native.py" "$work/family1" "$work/native" "$work/base" "$work/replayed" --sensitivity
python3 -B "$suite/yago_receipts.py" "$baseline"
