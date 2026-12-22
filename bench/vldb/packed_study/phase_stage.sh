#!/usr/bin/env bash
# Stage the registered opening controls and allocate only in this disposable worker.
set -euo pipefail
if [ "$#" -ne 1 ]; then
    echo "usage: bash bench/vldb/packed_study/phase_stage.sh NEW_DIRECTORY" >&2
    exit 2
fi
out=$1
src=bench/vldb/packed_study
bash "$src/acquire_stage.sh" "$out"
probe="$out/crates/triplelight-storage/src/disk_index/reader/acquire_probe"
mkdir "$probe/io_path" "$probe/scan" "$probe/faults" "$probe/scan/scoped"
cp "$src/phase_probe/direct.rs" "$probe/io_path/"
cp "$src/phase_probe/failure.rs" "$probe/faults/"
cp "$src/phase_probe/scoped.rs" "$probe/scan/"
cp "$src/phase_probe/plan.rs" "$probe/scan/scoped/"
printf '\npub(super) mod direct;\n' >> "$probe/io_path.rs"
printf '\nmod scoped;\n' >> "$probe/scan.rs"
printf '\nmod failure;\n' >> "$probe/faults.rs"
# Reuse the exact process allocator adapter. No production entry points.
python3 -B - "$src" "$probe" <<'PY'
from pathlib import Path
import sys
src, probe = map(Path,sys.argv[1:])
header = (src/"batch_probe.rs").read_text().split("\ntype Key =",1)
if len(header) != 2 or header[0].count("unsafe impl GlobalAlloc for Observed") != 1:
    raise ValueError("allocator adapter changed")
lines = [s for s in header[0].splitlines() if not s.startswith(("use triplelight", "    hint::"))]
body = (src/"phase_probe/measure.rs").read_text()
(probe/"scan/scoped/measure.rs").write_text("\n".join(lines)+"\n"+body)
PY
