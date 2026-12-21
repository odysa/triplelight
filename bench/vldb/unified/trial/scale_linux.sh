#!/usr/bin/env bash
# Start once on the read-only mapped store. Retain the entire work root on error.
set -euo pipefail
umask 077
[[ $# == 3 ]] || { echo 'usage: scale_linux.sh SUITE STORE NEW_ROOT' >&2; exit 2; }
suite=$(realpath "$1")
store=$(realpath "$2")
mkdir "$3"
root=$(realpath "$3")
cd "$(dirname "$0")"
export RAYON_NUM_THREADS=1 LC_ALL=C PYTHONDONTWRITEBYTECODE=1
ulimit -c 0
ulimit -v 25165824
[[ "$(uname -sm)" == "Linux x86_64" ]]
cat /proc/sys/kernel/random/boot_id > "$root/boot"
uname -a > "$root/kernel"
lscpu > "$root/cpu"
df -PB1 "$root" > "$root/before"
python3 -B scale_run.py plan "$root"
python3 -B scale_feed.py "$root" --store "$store" --suite "$suite"
python3 -B ../radical/study/fixtures/sizing.py "$root/feed/spo/stdout" "$root/feed/pos/stdout" > "$root/sizing.json"
python3 -B scale_run.py oracle "$root" --source "$root/source"
python3 -B scale_run.py scans "$root" --source "$root/source" --binary "$suite/reference-scans"
cmp "$root/boot" /proc/sys/kernel/random/boot_id
status=0
python3 -B scale_run.py measure "$root" --source "$root/source" --binary "$suite/relation-trial" || status=$?
python3 -B scale_feed.py "$root" --replay
python3 -B scale_run.py replay "$root" > "$root/replayed"
test -s "$root/scan-results.json"
cmp "$root/boot" /proc/sys/kernel/random/boot_id
# This separate ablation changes the incoming role constructor. It never
# contributes a query timing or an additional start to the layout matrix.
expected="$root/runs/00-G-build-ranked/image"
if [[ -s "$expected" ]] && python3 -B - "$root" "$expected" <<'PY'
from pathlib import Path
import sys
from resources import identity
from scale_policy import require, read
item=read(Path(sys.argv[1])/"matrix.json")["attempts"]["00-G-build-ranked"]
require(item["status"]=="ok" and item["phases"][0]["image"]==identity(Path(sys.argv[2])), "no validated reference")
PY
then
    python3 -B group_panel.py "$suite/relation-trial" "$root/source/rows.bin" "$expected" "$root/builders" \
        --bands --cache cold --timeout 360 || status=$?
else
    echo "missing reference" > "$root/builders-skipped"
    status=1
fi
cmp "$root/boot" /proc/sys/kernel/random/boot_id
df -PB1 "$root" > "$root/after"
echo "$status" > "$root/exit"
exit "$status"
