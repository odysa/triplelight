#!/usr/bin/env bash
# Keep all derived files out of the checked-out evidence.
set -euo pipefail
cd "$(dirname "$0")"
python=${PYTHON:-python3}
check() {
    "$python" -IBS -Werror "$@"
}
scratch=$(mktemp -d "${TMPDIR:-/tmp}/path-return.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT
if [[ $# != 0 ]]; then
    if [[ $# != 2 || $1 != --history ]]; then
        echo "usage: bash verify.sh [--history FULL_CLONE]" >&2
        exit 2
    fi
fi

check source/verify.py
check source/tests.py
check acquisition/verify.py --source source
check acquisition/tests.py
check peel/verify.py --source source
check peel/test_peeling.py
check peel/test_replay.py

# Recover the exact source dictionary from this packet even when a later
# checkout changes the corresponding files. The verifier pins their contents.
check - "$scratch" <<'PY'
import hashlib
import json
import lzma
from pathlib import Path
import sys

root = Path(sys.argv[1])
catalog = Path("../path-union-source-01/final.sha256").read_bytes()
if hashlib.sha256(catalog).hexdigest() != "56aed4f22553ad77f81120b6d0099081433c3abaaa80aa86405f8151cc0dfbe3":
    raise SystemExit("unexpected integration manifest")
with lzma.open("integration.json.xz") as src:
    data = src.read(1_048_577)
if len(data) > 1_048_576:
    raise SystemExit("oversized source snapshot")
files = json.loads(data)
if sorted(files) != sorted(line.split("  ", 1)[1] for line in catalog.decode().splitlines()):
    raise SystemExit("unexpected integration files")
for name, text in files.items():
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as out:
        out.write(text.encode())
PY
check ../path-union-source-01/verify.py --final "$scratch" --bind real=source \
    --bind sparse=../path-union-sparse-01/evidence/producer "$@"
check ../path-union-source-01/test_verify.py --final "$scratch"
