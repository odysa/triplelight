#!/usr/bin/env bash
# Only local projections, model inputs and simulated worker transcripts.
set -euo pipefail
cd "$(dirname "$0")"
python3 -IBS -Werror - <<'PY'
from hashlib import sha256
from pathlib import Path

manifest = Path("SHA256SUMS").read_bytes()
if sha256(manifest).hexdigest() != "7b3d4ec3d4680b6cad5b9c411dd287aaa725c4fbc94e2cdb87fe56d1063f3cf4":
    raise SystemExit("sparse peer manifest changed")
for entry in manifest.decode("ascii").splitlines():
    pin, name = entry.split("  ")
    if sha256(Path(name).read_bytes()).hexdigest() != pin:
        raise SystemExit("sparse peer input changed " + name)
PY
python3 -IBS -Werror test_replay.py
python3 -IBS -Werror test_rust_replay.py
python3 -IBS -Werror replay.py | diff -u results.md -
python3 -IBS -Werror rust_replay.py --pin e24de3cdad163071edf6a10f544b1eade5ea0a4b25785a919e025a0d6bfe5bef | diff -u rust-results.md -
python3 -IBS -Werror chart.py --check
cd ../../vldb/sparse-count
python3 -IBS -Werror generate.py
python3 -IBS -Werror test_generate.py
python3 -IBS -Werror methods/test_offline.py
