#!/bin/bash
# One offline local campaign. Keep pins, logs, statuses and rejected responses.
set -euo pipefail
set -C
umask 077
if [[ $# != 3 ]]; then
    echo 'usage: bash run.sh NEW_RUN RELEASE_DIRECTORY BUILD_LOG' >&2
    exit 2
fi
K=$(cd "$(dirname "$0")" && pwd -P)
run=$1
release=$2
build_log=$3
py=("${PG338_PYTHON:-python3.12}" -IBS -Werror)
: "${PG338_SOURCE:?Set the pre-build fingerprint}"
: "${PG338_BUILD:?Set the command that produced both binaries}"
[[ ! -L "$run" && ! -e "$run" && -d "$release" && -s "$build_log" ]]
(cd "$K" && shasum -a 256 -c SHA256SUMS)
[[ "$("${py[@]}" "$K/trial.py" fingerprint)" == "$PG338_SOURCE" ]]
"${py[@]}" "$K/reference.py" prepare "$run"
failure_census() {
    local rc=$?
    if [[ $rc -ne 0 ]]; then
        "${py[@]}" "$K/grade.py" failures "$run" >"$run/failure-census.jsonl" || true
    fi
    exit "$rc"
}
trap failure_census EXIT
capture_page_phase() {
    local phase=$1 rc=0
    shift
    "${py[@]}" "$@" > "$run/$phase.pin" 2> "$run/$phase.err" || rc=$?
    printf '%s\n' "$rc" > "$run/$phase.rc"
    if [[ $rc -ne 0 ]]; then
        cat "$run/$phase.err" >&2
        return "$rc"
    fi
    printf '%s  %s\n' "$(cat "$run/$phase.pin")" "$phase"
}
PG338_UNTIL=$(( $(date +%s) + 550 ))
export PG338_UNTIL
capture_page_phase plan "$K/trial.py" register "$run" "$release" "$build_log"
PG338_PLAN=$(cat "$run/plan.pin")
export PG338_PLAN
capture_page_phase diagnostic "$K/trial.py" diagnostic "$run"
PG338_GATE=$(cat "$run/diagnostic.pin")
export PG338_GATE
capture_page_phase check "$K/grade.py" check "$run"
capture_page_phase timed "$K/trial.py" timed "$run"
PG338_TIMED=$(cat "$run/timed.pin")
export PG338_TIMED
capture_page_phase report "$K/grade.py" grade "$run" "$run/report"
cat "$run/report/summary.json"
