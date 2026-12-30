#!/usr/bin/env bash
set -euo pipefail
umask 077
ulimit -c 0
if (( $# != 1 )); then
    echo 'Usage: bash build.sh FRESH_BUILD' >&2
    exit 64
fi
export RUST_BACKTRACE=0 RUSTUP_TOOLCHAIN=1.100.0
src=$(cd -- "$(dirname -- "$0")" && pwd -P)
py=${PYTHON:-python3.12}
build=$("$py" -IBS -Werror -c '
from pathlib import Path
import sys
target = Path(sys.argv[1]).absolute()
if target.resolve().is_relative_to(Path(sys.argv[2])):
    raise SystemExit("build outside the release")
print(target)
' "$1" "$src")
mkdir "$build"
export TMPDIR="$build"
bash "$src/verify.sh" --stage "$build/core"
(
    cd "$build/core"
    rustc -vV > "$build/toolchain"
    grep -qx 'release: 1.100.0' "$build/toolchain"
    rustc --edition=2024 -Dwarnings -C overflow-checks=yes -O --test main.rs -o "$build/tests"
    "$build/tests" --test-threads=1 | tee "$build/tests.log"
    rustc --edition=2024 -Dwarnings -C overflow-checks=yes -O main.rs -o "$build/worker"
    "$py" -IBS -Werror oracle.py "$build/worker" "$build/toy" > "$build/oracle.json"
    "$py" -IBS -Werror -c 'from hashlib import file_digest
with open("../worker", "rb") as f:
    print(file_digest(f, "sha256").hexdigest())' > "$build/worker.sha256"
)
bash "$src/verify.sh" --native "$build"
cat "$build/worker.sha256"
