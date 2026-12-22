#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
rust=(rustc --edition=2021 -Dwarnings -Copt-level=1 -Ccodegen-units=1)
for target in main; do
    "${rust[@]}" --test "radical/$target.rs" -o "$out/test"
    "$out/test" --test-threads=1
done
"${rust[@]}" radical/conformance.rs -o "$out/check"
"$out/check"
cd radical
for bin in main study/experiment study/paths study/ingest study/tilings; do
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
