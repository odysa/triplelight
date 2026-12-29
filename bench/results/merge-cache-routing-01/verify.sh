#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
python="${PYTHON:-python3}"
case "$#/${1:-}" in
  0/) expected=expected.txt ;;
  1/--extended) expected=extended.txt ;;
  *) echo "usage: bash verify.sh [--extended]" >&2; exit 2 ;;
esac

"$python" -IBS -Werror - <<'PY'
from hashlib import sha256
from pathlib import Path

files = (
    "FOREST.md", "MEMO.md", "PROOF.md", "README.md", "ROUTES.md",
    "expected.txt", "extended.txt", "forest.py", "verify.py", "verify.sh",
)
manifest = "".join(
    f"{sha256(Path(name).read_bytes()).hexdigest()}  {name}\n"
    for name in files
)
if Path("SHA256SUMS").read_bytes() != manifest.encode("ascii"):
    raise SystemExit("route packet manifest mismatch")
PY

"$python" -IBS -Werror verify.py "$@" | cmp - "$expected"
cat "$expected"
