#!/usr/bin/env bash
# Start in a new directory with the two examples and trusted inputs.
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
prev="$d/../embedded-bridge-transfer-01"
: "${DEGREE_DIR:?set the absolute path of the authenticated degree store}"
export DEGREE_DIR RELAXED=1
mkdir out scratch
python3 -B "$prev/patterns.py"
unzip -q "$prev/source.zip" measure.py
unzip -q "$d/source.zip" page.sh
ln -s pages-pilot pages
python3 -B measure.py direct transfer decode-direct-1024,decode-pilot-1024,decode-hybrid-1024 3
python3 -B "$d/analyze.py" "$prev" direct direct,pilot,hybrid 3
ln -sf pages-skip pages
python3 -B measure.py fences transfer decode-control-1024,decode-indexed-1024 4
python3 -B "$d/analyze.py" "$prev" fences control,indexed 4
