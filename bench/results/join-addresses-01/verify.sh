#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# -lt 1 || $# -gt 2 || $1 != /* ]]; then
    echo 'Expected a fresh absolute scratch path and, optionally, an absolute path to the SPO file.' >&2
    exit 2
fi
if [[ $# == 2 && $2 != /* ]]; then
    echo 'Expected an absolute SPO path.' >&2
    exit 2
fi
cd "$(dirname "$0")"
out=$1
mkdir "$out"
export TMPDIR="$out"
py=${PYTHON:-python3.12}
if command -v sha256sum >/dev/null; then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
"$py" -IBS -Werror - <<'FILES'
import hashlib
import json
from pathlib import Path
record = json.loads(Path('evidence/RECORD.json').read_text())
for key in ('rust', 'checks', 'references'):
    for name, expected in record[key].items():
        original = Path(name).read_bytes()
        if name in ('support.py', 'edges.py', 'tables.py'):
            original += bytes([10])
        if hashlib.sha256(original).hexdigest() != expected:
            raise ValueError(name)
FILES
"$py" -IBS -Werror report.py evidence/census.tsv evidence/receipts.tsv | cmp - evidence/report.json
"$py" -IBS -Werror tables.py | cmp - TABLES.md
rustfmt --edition 2024 --check src/main.rs
rustc --edition 2024 -Ccodegen-units=1 -Dwarnings -O src/main.rs -o "$out/address"
"$py" -IBS -Werror oracle.py "$out/address" --smoke > "$out/smoke.json"
cmp "$out/smoke.json" evidence/smoke.json
"$py" -IBS -Werror edges.py "$out/address" > "$out/edges.json"
cmp "$out/edges.json" evidence/edges.json
"$py" -IBS -Werror support.py | cmp - evidence/support.json
"$py" -IBS -Werror oracle.py "$out/address" > "$out/oracle.json"
cmp "$out/oracle.json" evidence/oracle.json
if [[ $# == 2 ]]; then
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
    "$out/address" raw "$raw" "$out/receipts.tsv" > "$out/census.tsv"
    check_source
    cmp "$out/census.tsv" evidence/census.tsv
    cmp "$out/receipts.tsv" evidence/receipts.tsv
fi
echo 'Rank certificate checks passed.'
