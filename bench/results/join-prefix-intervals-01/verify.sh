#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PYTHON=${PYTHON:-python3}
tmpdir=$(mktemp -d)
trap 'rm -f "$tmpdir/result" && rmdir "$tmpdir"' EXIT
for script in check adversary split; do
    expected=$script
    if [[ $script == check ]]; then expected=result; fi
    "$PYTHON" -IBS -Werror - "$script" >"$tmpdir/result" <<'PY_REPLAY'
from pathlib import Path
import runpy, sys
sys.path.insert(0, str(Path.cwd()))
runpy.run_path(sys.argv[1]+".py", run_name="__main__")
PY_REPLAY
    cmp "$tmpdir/result" "$expected.json"
done
echo 'Prefix, rank and split-disclosure checks passed'
