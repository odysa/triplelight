#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
rust=(rustc --edition=2021 -Dwarnings -Copt-level=1 -Ccodegen-units=1)
for target in main study/fixtures/census study/ingest study/replay study/fixtures/prefix_debt/main; do
    "${rust[@]}" -Coverflow-checks=on --test "radical/$target.rs" -o "$out/test"
    "$out/test" --test-threads=1
done
"${rust[@]}" radical/conformance.rs -o "$out/check"
"$out/check"
cd radical
for bin in main study/experiment study/paths study/ingest study/tilings study/fixtures/census; do
    "${rust[@]}" "$bin.rs" -o "$out/${bin##*/}"
done
python3 -B study/tilings.py results/rect/structural.jsonl
for check in mixed pareto; do
    python3 -B "study/$check.py" | cmp - "results/rect/$check.json"
done

check_evidence() {
    python3 -B "study/fixtures/$1.py" "results/spans/${2}panel.jsonl"
    python3 -B "study/fixtures/$1.py" "results/spans/${2}large.jsonl" --large
}
check_evidence migration routing/dual-
check_evidence journal routing/journal-
check_evidence pages routing/pages-
check_evidence scans/spo scans/
check_evidence scans/opening scans/open-
check_evidence scans/walk scans/walk-

python3 -B -m unittest discover -s study/fixtures -p 'test_native_budget.py'
python3 -B study/fixtures/counted.py "$out/ingest" "$out/census"
python3 -B study/fixtures/wire.py results/spans/routing/wire-large.jsonl

"${rust[@]}" -Coverflow-checks=on --cfg 'feature="footprint"' --test study/paired.rs -o "$out/test"
"$out/test" --test-threads=1
"${rust[@]}" -Coverflow-checks=on --cfg 'feature="footprint"' study/paired.rs -o "$out/paired"
"${rust[@]}" -Coverflow-checks=on study/fixtures/registry.rs -o "$out/oracle"
(
    cd study/fixtures/head_pairs
    R=../../../results/spans/heads
    HEAD_EXE="$out/paired" HEAD_ORACLE="$out/oracle" python3 -B -m unittest discover
    python3 -B outcomes.py "$R/primary.jsonl" "$R/extra.jsonl" --higher "$R/larger.jsonl" >"$out/outcomes.tsv"
    python3 -B paged.py "$R/paged.jsonl" --exe-sha256 20af12d5120a7a9068f8ded88f8adab127388165cb089efda1db1a18edb68417
    python3 -B serial.py "$R/serial.jsonl" --exe-sha256 2658fbbef8ee415f621721987090263ec3aa56ac7bcd301122adb510be6d1cef
    python3 -B transfer.py "$R/transfer.jsonl"
    python3 -B transfer_table.py "$R/transfer.jsonl" | cmp - "$R/transfer.tsv"
)

bash study/fixtures/check_points.sh
