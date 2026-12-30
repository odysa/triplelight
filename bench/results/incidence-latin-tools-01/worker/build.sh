#!/bin/sh
# Build the three candidates only. No benchmark or data access.
set -eu
umask 077
if [ "$#" -ne 3 ]; then
    echo "usage: sh build.sh REPOSITORY NEW_SOURCE NEW_BUILD" >&2
    exit 2
fi
here=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
PYTHON=$(command -v "${PYTHON:-python3}")
export PYTHON
sh "$here/verify.sh"
"$PYTHON" -IBS -Werror - "$here" "$@" <<'PYWORK'
from pathlib import Path
import sys
here, repo, source, build = (Path(s).resolve() for s in sys.argv[1:])
if source == build or any(p.exists() or not p.parent.is_dir() or p.is_relative_to(repo)
                         or p.is_relative_to(here) for p in (source, build)):
    raise ValueError("use two distinct fresh destinations outside the checkout and kit")
PYWORK
"$PYTHON" -IBS -Werror "$here/restore.py" extract "$1" "$2"
source_dir=$(CDPATH='' cd "$2" && pwd -P)
mkdir "$3"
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
    cargo +1.100.0 build --offline --locked --release --features server,incidence --bin triplelight
    cargo +1.100.0 build --offline --locked --release \
        --manifest-path bench/vldb/wdbench/Cargo.toml --features owned,incidence \
        --bin wdbench-ids --bin wdbench-owned
) > "$work/build.log" 2>&1
"$PYTHON" -IBS -Werror "$here/restore.py" verify "$source_dir"
(
    cd "$work/target/release"
    sha256sum triplelight wdbench-ids wdbench-owned
) > "$work/binaries.sha256"
cat "$work/binaries.sha256"
