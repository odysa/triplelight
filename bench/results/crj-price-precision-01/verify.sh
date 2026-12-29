#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

exec "${PYTHON:-python3}" -IBS -Werror - <<'PY'
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from time import monotonic


deadline = monotonic() + 50
files = set()
for line in Path("SHA256SUMS").read_text(encoding="utf-8").splitlines():
    digest, name = line.split("  ", 1)
    if name in files or Path(name).name != name:
        raise SystemExit(f"Bad manifest entry for {name}")
    if sha256(Path(name).read_bytes()).hexdigest() != digest:
        raise SystemExit(f"Digest mismatch for {name}")
    files.add(name)

for script in ("bounds", "path", "path_review", "power", "fixed"):
    program = script + ".py"
    report = script + (".tsv" if script == "power" else ".json")
    if not {program, report, "verify.sh"}.issubset(files):
        raise SystemExit(f"Missing manifest entry for {script}")
    command = [sys.executable, "-IBS", "-Werror", program]
    result = subprocess.check_output(command, timeout=deadline-monotonic())
    if result != Path(report).read_bytes():
        raise SystemExit(f"Output differs from {report}")
    print(f"Reproduced {report}")
PY
