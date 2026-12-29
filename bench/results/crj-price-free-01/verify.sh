#!/usr/bin/env bash
# Replay the frozen small examples with one isolated interpreter at a time.
set -euo pipefail
cd "$(dirname "$0")"
python_cmd="${PYTHON:-python3}"
exec "$python_cmd" -IBS -Werror - "$@" <<'PY'
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys

CASES = {
    "check": "report.json", "families": "families.json", "flow": "flow.txt",
    "closed": "closed.json", "hard": "hard.json", "two": "two.json",
    "ordering": "ordering.txt",
}
MAIN = {
    "README.md", "FACE.md", "SMALL.md", "BAND.md", "MATCHED.md", "TWO.md",
    "GROUPS.md", "CHECKS.md", "SOURCES", "verify.sh",
}


def check_manifest():
    expected = MAIN | {"checks/" + name + ".py" for name in CASES}
    expected |= {"checks/" + name for name in CASES.values()}
    manifest = Path("SHA256SUMS")
    if manifest.is_symlink() or Path("checks").is_symlink():
        raise SystemExit("Use a regular manifest and a local checks directory")
    for line in manifest.read_text(encoding="ascii").splitlines():
        digest, _, name = line.partition("  ")
        if name not in expected or not re.fullmatch("[a-f0-9]{64}", digest):
            raise SystemExit(f"Unknown, duplicate or malformed entry {name!r}")
        expected.remove(name)
        path = Path(name)
        if not path.is_file() or path.is_symlink():
            raise SystemExit(f"Missing or nonregular file {name}")
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Digest mismatch for {name}")
    if expected:
        raise SystemExit(f"Missing manifest entries {sorted(expected)}")
    names = {name + ".py" for name in CASES} | set(CASES.values())
    if {p.name for p in Path("checks").iterdir()} != names:
        raise SystemExit("Unexpected checks directory contents")
    print("All local digests match", flush=True)


if sys.argv[1:] not in ([], ["--hashes-only"]):
    raise SystemExit("Usage: bash verify.sh [--hashes-only]")
if not __debug__:
    raise SystemExit("Run with assertions enabled")
check_manifest()
if not sys.argv[1:]:
    for script, report in CASES.items():
        output = subprocess.check_output(
            [sys.executable, "-IBS", "-Werror", script + ".py"],
            cwd="checks", stdin=subprocess.DEVNULL,
        )
        if output != Path("checks", report).read_bytes():
            raise SystemExit(f"Report mismatch for {report}")
        print(f"Reproduced checks/{report}", flush=True)
PY
