#!/bin/sh
# Use an existing clean checkout of the public source revision from README.md.
set -eu
test "$#" -eq 2 || { echo 'usage: sh build.sh SOURCE NEW_TARGET' >&2; exit 2; }
src=$(cd "$1" && pwd -P)
mkdir "$2"
CARGO_TARGET_DIR=$(cd "$2" && pwd -P)
export CARGO_TARGET_DIR
export CARGO_NET_OFFLINE=true CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=3 RAYON_NUM_THREADS=1
unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTC_WRAPPER
cd "$src"
cargo +1.100.0 build --release --locked --offline --features server --bin triplelight --example embedded_bench
mkdir "$CARGO_TARGET_DIR/workers"
cp "$CARGO_TARGET_DIR/release/triplelight" "$CARGO_TARGET_DIR/workers/"
cp "$CARGO_TARGET_DIR/release/examples/embedded_bench" "$CARGO_TARGET_DIR/workers/"
