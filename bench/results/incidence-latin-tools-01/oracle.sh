#!/bin/sh
# Linux only. Read a private V5 graph and recover both orientations.
set -eu
umask 077
if [ "$#" -ne 5 ]; then
    echo "usage: sh oracle.sh REPOSITORY RESULTS STAGED V5 NEW_WORK" >&2
    exit 2
fi
here=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
repo=$(CDPATH='' cd "$1" && pwd -P)
results=$(CDPATH='' cd "$2" && pwd -P)
staged=$(CDPATH='' cd "$3" && pwd -P)
v5=$(CDPATH='' cd "$4" && pwd -P)
PYTHON=$(command -v "${PYTHON:-python3}")
export PYTHON
sh "$here/verify.sh"
"$PYTHON" -IBS -Werror "$here/stage.py" verify "$results" "$staged"
"$PYTHON" -IBS -Werror - "$5" "$here" "$repo" "$results" "$staged" "$v5" <<'PYREF'
from pathlib import Path
import sys
target = Path(sys.argv[1]).resolve()
if any(target.is_relative_to(Path(d)) for d in sys.argv[2:]):
    raise ValueError("use an external output")
PYREF
mkdir "$5"
work=$(CDPATH='' cd "$5" && pwd -P)
cd "$work"
mkdir tmp
unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS CARGO_BUILD_TARGET
export TMPDIR="$work/tmp" RUSTUP_TOOLCHAIN=1.100.0
export CARGO_INCREMENTAL=0 CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$work/target"
"$PYTHON" -IBS -Werror "$results/factor-pages-source-01/restore.py" "$repo" base "$work/base"
sh "$staged/oracle/build.sh" "$work/base/src" "$work/build" > build.log 2>&1
cmp "$here/oracle/inputs.sha256" build/input.sha256
binary=$(cut -d ' ' -f 1 build/binary.sha256)
printf 'oracle binary %s\n' "$binary"
"$PYTHON" -IBS -Werror "$staged/oracle/reference.py" "$work/build/realproof606" \
    "$v5" "$staged/oracle/cases.json" "$work/check" --wraps --full-hash \
    --binary-sha "$binary" > check.log 2>&1
cat check.log
receipt=$(awk '$2 == "receipt.json" {print $1}' check.log)
"$PYTHON" -IBS -Werror "$staged/oracle/replay.py" "$work/check" "$receipt"
"$PYTHON" -IBS -Werror "$here/stage.py" pages "$staged/kit" "$work/check/pages.json"
