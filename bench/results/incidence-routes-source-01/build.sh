#!/bin/sh
# Fresh Linux build of the two research targets. No enrollment or measurements.
set -eu
umask 077
if [ "$#" -lt 3 ] || [ "$#" -gt 4 ]; then
    echo "usage: sh build.sh REPOSITORY NEW_SOURCE NEW_BUILD [RESULTS]" >&2
    exit 2
fi
here=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
py=$(command -v "${PYTHON:-python3.12}")
results=${4:-"$here/.."}
"$py" -IBS -Werror - "$here" "$1" "$2" "$3" <<'PY'
from pathlib import Path
import sys
here, repo, source, build = (Path(p).resolve() for p in sys.argv[1:])
if source == build or any(
    p.exists() or not p.parent.is_dir() or p.is_relative_to(repo) or p.is_relative_to(here)
    for p in (source, build)
):
    raise ValueError("choose separate fresh paths outside the repository and packet")
PY
"$py" -IBS -Werror "$here/projection.py" extract "$1" "$2" --results "$results"
mkdir "$3"
source_dir=$(CDPATH='' cd "$2" && pwd -P)
work=$(CDPATH='' cd "$3" && pwd -P)
cd "$source_dir"
unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS CARGO_BUILD_TARGET
mkdir "$work/tmp"
export TMPDIR="$work/tmp"
export CARGO_TARGET_DIR="$work/target" CARGO_BUILD_JOBS=2 CARGO_INCREMENTAL=0
export CARGO_NET_OFFLINE=true
(
    set -ex
    rustc +1.100.0 -vV
    cargo +1.100.0 -V
    cargo +1.100.0 build --locked --offline --release --features server,incidence --bin triplelight
    cargo +1.100.0 build --locked --offline --release \
        --manifest-path bench/vldb/wdbench/Cargo.toml --features owned,incidence --bin wdbench-ids
) >"$work/build.log" 2>&1
"$py" -IBS -Werror "$here/projection.py" verify "$source_dir"
(cd "$work/target/release" && sha256sum wdbench-ids triplelight) >"$work/binaries.sha256"
cat "$work/binaries.sha256"
