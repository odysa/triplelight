#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if (( $# )); then
    echo 'usage: bash verify.sh' >&2
    exit 2
fi
python="${PYTHON:-python3}"

"$python" -IBS -Werror - <<'PY'
from hashlib import sha256
from pathlib import Path

files = ("PROOF.md", "README.md", "expected.txt", "ranks.py", "verify.py", "verify.sh")
manifest = "".join(
    f"{sha256(Path(name).read_bytes()).hexdigest()}  {name}\n" for name in files
)
if Path("SHA256SUMS").read_bytes() != manifest.encode("ascii"):
    raise SystemExit("packet manifest mismatch")
PY

{
    "$python" -IBS -Werror ranks.py &&
    "$python" -IBS -Werror verify.py
} | cmp - expected.txt
cat expected.txt
