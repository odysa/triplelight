#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [ "$#" -ne 0 ]; then
    echo "usage: bash verify.sh" >&2
    exit 2
fi
python="${PYTHON:-python3}"
"$python" -IBS -Werror - <<'PY'
from hashlib import sha256
from pathlib import Path

names = ("PROOF.md", "README.md", "expected.txt", "verify.py", "verify.sh")
manifest = "".join(
    f"{sha256(Path(name).read_bytes()).hexdigest()}  {name}\n" for name in names
)
if Path("SHA256SUMS").read_bytes() != manifest.encode("ascii"):
    raise SystemExit("packet checksum mismatch")
PY
"$python" -IBS -Werror verify.py | cmp - expected.txt
cat expected.txt
