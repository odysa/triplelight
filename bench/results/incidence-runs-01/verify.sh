#!/bin/sh
set -eu
cd "$(dirname "$0")"
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
py="${PYTHON:-python3}"
"$py" -IBS -Werror verify.py
"$py" -IBS -Werror test_receipts.py
"$py" -IBS -Werror - <<'PY'
import runpy
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

output = StringIO()
with redirect_stdout(output):
    runpy.run_path("test.py", run_name="__main__")
if output.getvalue() != Path("tests.txt").read_text():
    raise SystemExit("reference self-tests changed")
print(output.getvalue(), end="")
PY
