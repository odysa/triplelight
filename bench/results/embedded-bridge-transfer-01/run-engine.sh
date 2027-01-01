#!/usr/bin/env bash
# Run in a fresh directory with the pinned auxiliary files and three builds.
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
: "${DEGREE_DIR:?set to absolute path of the authenticated degree store}"
export DEGREE_DIR
mkdir out scratch
python3 -B "$d/patterns.py"
unzip -q "$d/source.zip" measure.py page.sh pilot.sh counters.sh
run_audit() {
    local label=$1 mode=$2
    python3 -B measure.py "$label" transfer "$mode" 1
    while read -r name rest;do
        LC_ALL=C sort -S 96M -T scratch "out/$name.tsv" | shasum -a256 | awk -v k="$name" '{print k,$1}'
    done < spec >"$label.sha256"
    cmp "$d/oracle.sha256" "$label.sha256"
}
ln -s pages-choose pages
run_audit audit audit-choose-1024
RELAXED=1 python3 -B measure.py compare transfer decode-control-1024,decode-hybrid-1024,decode-choose-1024 3
ln -sf pages-pilot pages
cp pilot.sh page.sh
run_audit confirm audit-pilot-1024
RELAXED=1 python3 -B measure.py follow transfer decode-choose-1024,decode-pilot-1024,decode-control-1024 3
ln -sf pages-io pages
cp counters.sh page.sh
RELAXED=1 python3 -B measure.py io transfer decode-control-1024,decode-hybrid-1024,decode-pilot-1024 1
