#!/usr/bin/env bash
# Reproduce one foreground sweep on a dedicated Linux benchmarking account.
# Always use frozen workers and a private bare snapshot, never a live database.
set -euo pipefail
umask 077
if [[ $# != 7 || ( "$1" != full && "$1" != gate ) ]]; then
    echo "usage: $0 gate|full QUERIES BARE_STORE A_BIN_DIR P_BIN_DIR V3_REFERENCE NEW_OUTPUT" >&2
    exit 2
fi
suite="$1"
queries=$(realpath -e "$2")
store=$(realpath -e "$3")
base=$(realpath -e "$4")
candidate=$(realpath -e "$5")
reference=$(realpath -e "$6")
output=$(realpath -m "$7")
here=$(cd "$(dirname "$0")" && pwd)
for bin in "$base"/{triplelight,wdbench-ids} "$candidate"/{triplelight,wdbench-ids}; do
    test -x "$bin"
done
mkdir "$output"
export RAYON_NUM_THREADS=4 TMPDIR="$output/scratch"
mkdir "$TMPDIR"
overall=0

measure() {
    local name="$1" mode="$2" arm="$3"
    shift 3
    local path="$output/$name" code=0
    local -a binary
    case "$mode" in
        ids)  binary=(--ids "$arm/wdbench-ids") ;;
        http) binary=(--http "$arm/triplelight") ;;
        *) return 2 ;;
    esac
    date -u +"%FT%TZ $name" | tee -a "$output/session.log"
    python3 -B "$here/residency.py" "$store" "$path.before.json" --cold
    bash "$here/delegated.sh" "$queries" "$store" "$path" "${binary[@]}" --suite "$suite" \
        --cache-mb 6144 --memory-mb 1024 --cgroup-memory-mb 12288 --timeout 60 --grace 2 \
        --max-rows 100000 --max-bytes 33554432 --reference "$reference" --isolated-bnodes "$@" \
        </dev/null >"$path.log" 2>&1 || code=$?
    printf '%s\n' "$code" >"$path.status"
    python3 -B "$here/residency.py" "$store" "$path.after.json"
    date -u +"%FT%TZ $name $code" | tee -a "$output/session.log"
    if ((code > 1)) || [[ ! -f "$path/receipt.json" || ! -f "$path/coverage.json" || ! -s "$path/samples.jsonl" ]]; then
        echo "interrupted sweep, see $path.log" >&2
        exit 2
    fi
    # A result disagreement must survive into the final exit code even
    # when all remaining workers succeed.
    if ((code != 0)); then overall=1; fi
}

policy=(--chain paid-pivots --product anchors --sip auto --anchor frontier --crj meeting)
measure A-ids ids "$base"
measure P-ids ids "$candidate" "${policy[@]}"
measure P-http http "$candidate" "${policy[@]}"
measure A-http http "$base"
exit "$overall"
