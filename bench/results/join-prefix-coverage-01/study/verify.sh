#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
out=$1
case "$out" in
    /*) ;;
    *) echo "Supply a fresh absolute scratch directory" >&2; exit 2 ;;
esac
mkdir "$out"
export TMPDIR="$out"
py=${PYTHON:-python3.12}
if command -v sha256sum >/dev/null; then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
"$py" -IBS -Werror report.py evidence/census.tsv | cmp - evidence/summary.tsv
"$py" -IBS -Werror tables.py | cmp - TABLES.md
rustfmt --edition 2024 --check src/main.rs
rustc --edition 2024 -Dwarnings -Ccodegen-units=1 -O src/main.rs -o "$out/profiles"
"$py" -IBS -Werror oracle.py "$out/profiles" > "$out/oracle.json"
cmp "$out/oracle.json" evidence/oracle.json
if test "$#" = 2; then
    raw=$2
    check_source() {
        "$py" -IBS -Werror - "$raw" <<'PY'
import hashlib
from pathlib import Path
import sys
p = Path(sys.argv[1])
with p.open("rb") as f:
    digest = hashlib.file_digest(f, "sha256").hexdigest()
if p.stat().st_size != 279_825_720 or digest != "3833ff0d82803dac854f949a305a95b830aab65781a2f760eab09e5f7bf032a3":
    raise ValueError("unexpected SPO extraction")
PY
    }
    check_source
    "$out/profiles" raw "$raw" > "$out/census.tsv"
    check_source
    cmp "$out/census.tsv" evidence/census.tsv
    "$py" -IBS -Werror witness.py "$raw" "$out/census.tsv" > "$out/witness.json"
    cmp "$out/witness.json" evidence/witness.json
fi
echo "Census checks passed."
