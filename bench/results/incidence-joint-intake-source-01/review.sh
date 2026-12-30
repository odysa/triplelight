#!/bin/bash
# Holder-only reviewer. Retain REVIEW privately, then publish only PUBLIC and the source kit.
set -euo pipefail
umask 077
if [[ $# != 7 && $# != 8 ]]; then
    echo 'usage: bash review.sh KITPIN RESULTS ARCHIVE PLAN CLOSED FRESH_PUBLIC FRESH_REVIEW [JOINT]' >&2
    exit 64
fi
kit=$(cd "$(dirname "$0")" && pwd -P)
results=$(cd "$2" && pwd -P)
archive=$(cd "$3" && pwd -P)
mkdir "$7"
review=$(cd "$7" && pwd -P)
trial=38cfdeb4533ec1a2e327a3151e746a57bdcfacb40039db960a33b7f33deb3ba6
opts=("$kit/release.py" --pin "$1" --results "$results")
for py in python3.12 python3.14; do
    "$py" -IBS -Werror "${opts[@]}" check >"$review/$py.check"
    "$py" -IBS -Werror "$kit/protocol/tests.py" >"$review/$py.tests"
done
python3.12 -IBS -Werror "${opts[@]}" restore "$review/sources" >"$review/restore"
python3.14 -IBS -Werror "$kit/protocol/trial.py" --kit "$trial" replay "$archive" "$4" "$5" >"$review/private"
python3.12 -IBS -Werror "${opts[@]}" publish "$archive" "$4" "$5" "$6" | tee "$review/publish"
token=$(awk '/^published [0-9a-f]+$/ { print $2 }' "$review/publish")
verify=("${opts[@]}" replay "$6" "$token" --plan "$4" --closed "$5")
if [[ $# = 8 ]]; then verify+=(--joint "$8"); fi
python3.14 -IBS -Werror "${verify[@]}" | tee "$review/replay"
printf 'accepted %s\n' "$token"
