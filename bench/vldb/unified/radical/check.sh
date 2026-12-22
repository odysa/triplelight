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
