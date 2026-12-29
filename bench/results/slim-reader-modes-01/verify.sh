#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python=${PYTHON:-python3}
scratch=$(mktemp -d "${TMPDIR:-/tmp}/slim-replay.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT

check_packet() {
    "$python" -IBS -Werror "$@"
}
check_packet source/verify.py
check_packet - "$scratch" <<'PY'
from pathlib import Path
import sys

sys.path.insert(0, str(Path("acquisition").resolve()))
import verify

out = Path(sys.argv[1])
summary, pairs = verify.replay(Path("../slim-wd-queries-01").resolve())
(out / "summary.json").write_bytes(verify.encode(summary))
(out / "pairs.tsv").write_bytes(pairs)
PY
check_packet analysis/render.py --summary "$scratch/summary.json" --pairs "$scratch/pairs.tsv" --check
for section in acquisition analysis source; do
    check_packet "$section/tests.py"
done
