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

for line in Path("SHA256SUMS").read_text(encoding="ascii").splitlines():
    expected, name = line.split("  ", 1)
    if sha256(Path(name).read_bytes()).hexdigest() != expected:
        raise SystemExit(f"checksum mismatch for {name}")
PY
"$python" -IBS -Werror verify.py "$@" | cmp - "$expected"
cat "$expected"
