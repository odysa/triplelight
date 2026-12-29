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
py=("${PG339_PYTHON:-python3.12}" -IBS -Werror)
: "${PG339_SOURCE:?Set the pre-build fingerprint}"
: "${PG339_BUILD:?Set the command that produced both binaries}"
[[ ! -L "$run" && ! -e "$run" && -d "$release" && -s "$build_log" ]]
(cd "$K" && shasum -a 256 -c SHA256SUMS)
[[ "$("${py[@]}" "$K/trial.py" fingerprint)" == "$PG339_SOURCE" ]]
failure_census() {
    local rc=$?
    if [[ $rc -ne 0 && -d "$run" ]]; then
        "${py[@]}" "$K/grade.py" failures "$run" >"$run/failure-census.jsonl" || true
    fi
    exit "$rc"
}
trap failure_census EXIT
"${py[@]}" "$K/reference.py" prepare "$run"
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
PG339_UNTIL=$(( $(date +%s) + 550 ))
export PG339_UNTIL
capture_page_phase plan "$K/trial.py" register "$run" "$release" "$build_log"
PG339_PLAN=$(cat "$run/plan.pin")
export PG339_PLAN
capture_page_phase diagnostic "$K/trial.py" diagnostic "$run"
PG339_GATE=$(cat "$run/diagnostic.pin")
export PG339_GATE
capture_page_phase check "$K/grade.py" check "$run"
capture_page_phase timed "$K/trial.py" timed "$run"
PG339_TIMED=$(cat "$run/timed.pin")
export PG339_TIMED
capture_page_phase report "$K/grade.py" grade "$run" "$run/report"
"${py[@]}" - "$run/report/summary.json" <<'PY_STATUS'
import json
import sys
from pathlib import Path
s = json.loads(Path(sys.argv[1]).read_bytes())
for r in s["primary"]:
    print("C/R", r["api"], r["sweep"], r["gm"], "p99", r["pooled_p99"])
print("Directional criterion", s["meets_directional_target"], "slower paired calls", s["slower_calls"])
PY_STATUS
