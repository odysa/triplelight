#!/bin/bash
# Launch exactly one fresh attempt. This helper does not reclaim or replace prior outputs.
set -euo pipefail
umask 077
[[ $# == 5 ]] || { echo 'usage: bash slot.sh RESULTS WORKSPACE HDT SLOT FRESH_ATTEMPT' >&2; exit 2; }
K=$(cd "$(dirname "$0")" && pwd -P)
R=$(cd "$1" && pwd -P)
W=$(cd "$2" && pwd -P)
HDT=$3
slot=$4
[[ $HDT == /* && -f $HDT && ! -L $HDT && $slot =~ ^[0-7]$ ]]
python3.12 -IBS -Werror "$K/release.py" --results "$R" check
read -r index arm transport < <(sed -n "$((slot+1))p" "$K/protocol/schedule.txt")
[[ $index == "$slot" ]]
KIT="$W/sources/$arm"
if [[ $arm == seg ]]; then
    SOURCE="$K/seg"
    BIN="$W/seg"
    head -n 3 "$K/manifests/seg.txt" | cmp - "$BIN/SHA256SUMS"
else
    SOURCE="$K/held/driver"
    KIT="$KIT/driver"
    BIN="$W/held/bin"
    cmp "$K/manifests/held.txt" "$BIN/SHA256SUMS"
fi
cmp "$SOURCE/SHA256SUMS" "$KIT/SHA256SUMS"
(cd "$KIT" && shasum -a 256 -c SHA256SUMS >/dev/null)
(cd "$BIN" && shasum -a 256 -c SHA256SUMS >/dev/null)
PIN=$(shasum -a 256 "$BIN/SHA256SUMS" | cut -d' ' -f1)
mkdir -m 700 "$5"
OUT=$(cd "$5" && pwd -P)
printf '%s %s %s\n' "$index" "$arm" "$transport" >"$OUT/slot.txt"
shasum -a 256 "$HDT" | cut -d' ' -f1 >"$OUT/input.sha256"
tail -n 1 "$K/protocol/pins.txt" | cmp - "$OUT/input.sha256"
attempt_intake() {
    local label="$1" code=0
    shift
    "$@" >"$OUT/$label.log" 2>"$OUT/$label.err" || code=$?
    printf '%s\n' "$code" >"$OUT/$label.rc"
    return "$code"
}
DEST="$OUT/native"
attempt_intake build python3.12 -IBS -Werror "$KIT/acquire.py" "$transport" "$BIN" "$PIN" "$HDT" "$DEST"
SEAL=$(shasum -a 256 "$DEST/record/SEAL" | cut -d' ' -f1)
attempt_intake audit12 python3.12 -IBS -Werror "$KIT/audit.py" "$DEST/record" "$SEAL"
attempt_intake audit14 python3.14 -IBS -Werror "$KIT/audit.py" "$DEST/record" "$SEAL"
cmp "$OUT/audit12.log" "$OUT/audit14.log"
if [[ $arm == held ]]; then
    cmp "$K/held/readback.py" "$W/sources/held/readback.py"
    attempt_intake readback python3.12 -IBS -Werror "$W/sources/held/readback.py" \
        "$R/incidence-reversible-01" "$W/held" "$DEST/ready/db/graph.held" "$OUT/check"
fi
printf 'slot %s %s %s record %s\n' "$slot" "$arm" "$transport" "$SEAL"
