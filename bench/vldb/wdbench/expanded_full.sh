#!/usr/bin/env bash
# Fresh P vs expanded P, preserving W1's interface order and per-sweep eviction.
set -euo pipefail
umask 077
if [[ $# != 9 || ( "$1" != full && "$1" != gate ) || "$8" != --disjoint ||
      ( "$9" != 1 && "$9" != loop-guards ) ]]; then
    echo "usage: $0 gate|full QUERIES BARE_STORE P_BIN_DIR V3_REFERENCE NEW_OUTPUT COLLECTOR_SHA --disjoint 1|loop-guards" >&2
    exit 2
fi
suite=$1
queries=$(realpath -e "$2")
store=$(realpath -e "$3")
bin=$(realpath -e "$4")
reference=$(realpath -e "$5")
out=$(realpath -m "$6")
pin=$7
here=$(cd "$(dirname "$0")" && pwd)
if [[ $(python3 -B "$here/expanded_run.py" --collector-digest) != "$pin" ]]; then
    echo "wrong expanded collector" >&2
    exit 2
fi
test -x "$bin/wdbench-ids" && test -x "$bin/triplelight" || exit 2
mkdir "$out"
export TMPDIR="$out/scratch" RAYON_NUM_THREADS=4
mkdir "$TMPDIR"
base=(--chain paid-pivots --product anchors --sip auto --anchor frontier --crj meeting)
extra=(--support bits --closed components --bridge bits --crj-select bound --path-factor both --disjoint "$9")
overall=0

measure() {
    local path="$out/$1-$2" code=0
    local -a worker
    case "$2" in
        ids) worker=(--ids "$bin/wdbench-ids") ;;
        http) worker=(--http "$bin/triplelight") ;;
        *) return 2 ;;
    esac
    shift 2
    python3 -B "$here/residency.py" "$store" "$path.before.json" --cold
    bash "$here/delegated.sh" expanded "$queries" "$store" "$path" --collector-sha256 "$pin" \
        --suite "$suite" --reference "$reference" "${worker[@]}" "${base[@]}" "$@" \
        </dev/null >"$path.log" 2>&1 || code=$?
    printf '%s\n' "$code" >"$path.status"
    python3 -B "$here/residency.py" "$store" "$path.after.json"
    if ((code > 1)) || [[ ! -f "$path/receipt.json" || ! -f "$path/coverage.json" || ! -s "$path/samples.jsonl" ]]; then
        echo "interrupted sweep, see $path.log" >&2
        exit 2
    fi
    if ((code != 0)); then overall=1; fi
}

measure P ids
measure X ids "${extra[@]}"
measure X http "${extra[@]}"
measure P http
exit "$overall"
