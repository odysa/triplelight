#!/usr/bin/env bash
# Separate child of the frozen scope worker. No source edits outside the test copy.
set -euo pipefail
if [ "$#" -ne 1 ]; then
    echo "usage: bash bench/vldb/packed_study/pressure_stage.sh NEW_DIRECTORY" >&2
    exit 2
fi
out=$1
src=bench/vldb/packed_study
bash "$src/phase_stage.sh" "$out"
probe="$out/crates/triplelight-storage/src/disk_index/reader/acquire_probe/scan"
mkdir "$probe/scoped/pressure"
cp "$src/pressure_probe/pressure.rs" "$probe/scoped/"
cp "$src/pressure_probe/planner.rs" "$probe/scoped/pressure/"
printf '\nmod pressure;\n' >> "$probe/scoped.rs"
