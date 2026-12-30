#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
py=${PYTHON:-python3}
"$py" -IBS -Werror - <<'PY'
import hashlib
from pathlib import Path
names = ["HdtTables.java", "README.md", "pins.json", "raw.py", "relations.py", "tests.py", "verify.sh"]
expected = "".join(f"{hashlib.sha256(Path(name).read_bytes()).hexdigest()}  {name}\n" for name in names)
if Path("SHA256SUMS").read_bytes() != expected.encode("ascii"):
    raise SystemExit("raw-kit checksum mismatch")
print("Raw-kit file checksums OK")
PY
exec "$py" -IBS -Werror tests.py "$@"
