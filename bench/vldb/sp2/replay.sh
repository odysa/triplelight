#!/usr/bin/env bash
# Full diagnostic only. Offline CI replays the receipts instead.
set -euo pipefail
if [ "$#" -ne 1 ]; then echo "usage: $0 NEW_PRIVATE_DIRECTORY" >&2; exit 2; fi
mkdir -m 700 "$1"
work=$(cd "$1" && pwd -P)
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
suite=bench/vldb/sp2
raw="$work/receipts"
mkdir "$raw" "$work/java" "$work/tmp"
export TMPDIR="$work/tmp" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RAYON_NUM_THREADS=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS
ox=(uv run --isolated --with pyoxigraph==0.5.13 python -B)
curl -fsSL --proto '=https' -o "$work/upstream.tar.gz" \
    https://dbis.informatik.uni-freiburg.de/content/projects/SP2B/docs/sp2b-v1_01-full.tar.gz
"${ox[@]}" "$suite/prepare.py" "$work/upstream.tar.gz" "$work/graphs" 10000 100000 1000000
cp "$suite/pom.xml" "$work/java/"
mvn -q -f "$work/java/pom.xml" dependency:build-classpath -Dmdep.outputFile="$work/java/cp"
javac -J-XX:ActiveProcessorCount=1 -cp "$(cat "$work/java/cp")" -d "$work/java" "$suite/Sp2Reference.java"
python3 -B "$suite/compile_ask.py" "$work/build" --prefetch
build_sp2_release() {
    local source_dir="$1" dest="$2" pin="$3"
    mkdir "$dest"
    (
        cd "$source_dir"
        export CARGO_TARGET_DIR="$PWD/target"
        find crates src bench/vldb/wdbench/src vendor/tiny_http/src -name '*.rs' -exec touch {} +
        cargo +1.100.0 build --locked --release --bin triplelight --features server
        cp "$CARGO_TARGET_DIR/release/triplelight" "$dest/"
        printf '%s\n' "$pin" > "$dest/revision"
        cd bench/vldb/wdbench
        cargo +1.100.0 build --locked --release --features owned --bin wdbench-ids --bin wdbench-owned
        cp "$CARGO_TARGET_DIR/release/"wdbench-{ids,owned} "$dest/"
        cd "$dest"
        shasum -a 256 revision triplelight wdbench-ids wdbench-owned > checksums
    )
}
for name in main system; do
    revision=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["revision"])' "$work/build/$name/probe.json")
    build_sp2_release "$work/build/$name" "$work/$name" "$revision"
done
subjects=("$work/main" "$work/system")
for n in 10000 100000 1000000; do
    scale="$work/graphs/$n"
    "${ox[@]}" "$suite/reference.py" "$work/java" "$scale" "$raw/ref-$n.jsonl"
    "${ox[@]}" "$suite/relations.py" "$scale" "$raw/relations-$n.json"
    python3 -B "$suite/trial.py" "${subjects[@]}" "$scale" "$raw/trial-$n.jsonl"
    python3 -B "$suite/trial.py" "${subjects[@]}" "$scale" "$raw/ask-$n.jsonl" --ask "$work/build"
done
"${ox[@]}" "$suite/check_equality.py" "$raw/eq-ref.jsonl" --java "$work/java"
for name in main system; do
    python3 -B "$suite/check_equality.py" "$raw/eq-$name.jsonl" --release "$name" "$work/$name"
    python3 -B "$suite/check_equality.py" "$raw/eq-$name-ask.jsonl" --release "$name" "$work/$name" --ask "$work/build"
done
scale="$work/graphs/1000000"
python3 -B "$suite/focus.py" "${subjects[@]}" "$scale" "$raw/focus.jsonl"
python3 -B "$suite/focus.py" "${subjects[@]}" "$scale" "$raw/factorial.jsonl" --factorial
python3 -B "$suite/pos_probe.py" "$work/system" "$scale" "$raw/pos.jsonl"
python3 -B "$suite/report.py" "$work/output" --seal "$raw"
python3 -B "$suite/focus_report.py" "$work/output" --seal "$raw/focus.jsonl"
python3 -B "$suite/factorial.py" "$work/output" --seal "$raw"
python3 -B "$suite/pos_probe.py" "$work/system" "$scale" "$raw/requests.jsonl" --requests
python3 -B "$suite/request_cost.py" "$work/output" --seal "$raw/requests.jsonl"
# Keep corrective releases distinct from both original panels.
(cd "$suite"; python3 -B -c 'from comparison_report import FIXES
for name, pin in FIXES.items():
    print(name, pin)') > "$work/followups"
stage_sp2_release() {
    local name="$1" revision="$2" directory="$work/build/$1"
    mkdir "$directory"
    git archive "$revision" Cargo.toml Cargo.lock README.md rust-toolchain.toml src crates vendor bench/vldb/wdbench |
        tar -xf - -C "$directory"
    build_sp2_release "$directory" "$work/$name" "$revision"
}
while read -r name revision <&3; do
    stage_sp2_release "$name" "$revision"
    python3 -B "$suite/check_equality.py" "$raw/eq-$name.jsonl" --release main "$work/$name" --revision "$revision"
done 3< "$work/followups"
check_sp2_comparisons() {
    local label="$1" arm name
    shift
    "${ox[@]}" "$suite/comparison.py" "$raw/$label-ref.jsonl" --java "$work/java" "$@"
    for name in main system first second; do
        arm=main
        if [ "$name" = system ]; then arm=system; fi
        python3 -B "$suite/comparison.py" "$raw/$label-$name.jsonl" --release "$arm" "$work/$name" \
            --revision "$(cat "$work/$name/revision")" "$@"
    done
}
check_sp2_comparisons cmp
check_sp2_comparisons windows --windows
python3 -B "$suite/correction.py" "$work/second" "$(cat "$work/second/revision")" "$work/graphs/10000" "$raw/correction.jsonl"
python3 -B "$suite/comparison_report.py" "$work/output" --seal "$raw"
pin=$(cd "$suite"; python3 -B -c 'from exact_release import PIN; print(PIN)')
stage_sp2_release exact "$pin"
for name in check_equality comparison; do
    python3 -B "$suite/$name.py" "$raw/$name-exact.jsonl" --release main "$work/exact" --revision "$pin"
done
python3 -B "$suite/comparison.py" "$raw/windows-exact.jsonl" --release main "$work/exact" --revision "$pin" --windows
python3 -B "$suite/correction.py" "$work/exact" "$pin" "$work/graphs/10000" "$raw/correction-exact.jsonl"
python3 -B "$suite/exact_release.py" "$work/output" --seal "$raw"
python3 -B "$suite/donor_probe.py" "$work/system" "$scale" "$raw/donors.jsonl"
python3 -B "$suite/donor_probe.py" "$work/system" "$scale" "$raw/unpriced.jsonl" --unpriced
python3 -B "$suite/donor_probe.py" "$work/system" "$scale" "$raw/lanes.jsonl" --lanes
python3 -B "$suite/donor_report.py" "$work/output" --seal "$raw"
echo "Checked summaries in $work/output"
