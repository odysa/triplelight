#!/bin/sh
# Recover the frozen engine inputs and run the small native verification only.
set -eu
umask 077
if [ "$#" -ne 2 ]; then
    echo "usage: sh native.sh REPOSITORY NEW_EXTERNAL_WORK" >&2
    exit 2
fi
here=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
PYTHON=$(command -v "${PYTHON:-python3}")
export PYTHON
py() { "$PYTHON" -IBS -Werror "$@"; }
sh "$here/verify.sh"
py "$here/prepare.py" stage "$1" "$2"
cd "$2"
work=$(pwd -P)
mkdir tmp
export TMPDIR="$work/tmp"
export CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
export CARGO_TARGET_DIR="$work/target"
unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS CARGO_BUILD_TARGET
rustc +1.100.0 -Vv > rustc.txt
cargo +1.100.0 -V > cargo.txt
"$PYTHON" -V > python.txt
example() {
    cargo +1.100.0 "$1" --offline --locked --release \
        --manifest-path "$work/build/Cargo.toml" --example "$2" --features incidence,spool
}
example test six969 > test.log 2>&1
example build six969 > worker.log 2>&1
bin="$CARGO_TARGET_DIR/release/examples/six969"
pin=$(py -c 'import hashlib, sys
with open(sys.argv[1],"rb") as f:
    print(hashlib.file_digest(f,"sha256").hexdigest())' "$bin")
printf '%s\n' "$pin" > worker.sha256
printf 'Worker SHA-256 %s\n' "$pin"

# This helper is a separate target, added only after sealing the worker.
cp "$here/fixture.rs" build/examples/extent_fixture.rs
example build extent_fixture > fixture.log 2>&1
env -i PATH=/usr/bin:/bin RAYON_NUM_THREADS=1 TMPDIR="$TMPDIR" \
    "$CARGO_TARGET_DIR/release/examples/extent_fixture" "$work/acquisition/tiny"
py "$here/prepare.py" complete "$work"
py acquisition/control.py run tiny "$bin" "$pin" "$work/acquisition/tiny/seg" \
    "$work/tiny" > tiny.log 2> tiny.err
test ! -s tiny.err
cat tiny.log
