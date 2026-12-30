#!/bin/sh
# Linux. Copy only the isolated source trees needed by this offline Cargo build.
set -eu
umask 077
if [ "$#" -ne 2 ]; then
    echo 'usage: sh build.sh SOURCE_ROOT NEW_WORK_DIR' >&2
    exit 2
fi
kit=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
source_dir=$(CDPATH='' cd "$1" && pwd -P)
mkdir -m 700 "$2"
work=$(CDPATH='' cd "$2" && pwd -P)
mkdir "$work/source"
(
    cd "$kit"
    sha256sum -c SHA256SUMS
)
cd "$source_dir"
for entry in Cargo.toml Cargo.lock crates src vendor; do
    cp -R "$entry" "$work/source/"
done
cd "$work/source"
sha256sum Cargo.toml Cargo.lock crates/triplelight-storage/Cargo.toml \
    crates/triplelight-storage/src/lib.rs crates/triplelight-storage/src/disk_snapshot/mod.rs \
    crates/triplelight-storage/src/disk_index/mod.rs crates/triplelight-core/src/storage.rs \
    crates/triplelight-core/src/model.rs crates/triplelight-rdf/src/lib.rs > "$work/input.sha256"
dest=crates/triplelight-storage/src/bin
mkdir -p "$dest"
mkdir "$dest/realproof606"
cp "$kit/main.rs" "$kit/ranks.rs" "$kit/tests.rs" "$dest/realproof606/"
rustc --version > "$work/toolchain"
cargo --version >> "$work/toolchain"
target=${CARGO_TARGET_DIR:-"$work/target"}
case "$target" in
    /*) ;;
    *) echo "target directory must be absolute" >&2; exit 2 ;;
esac
cargo build --target-dir "$target" --offline --locked --release -j 2 -p triplelight-storage --bin realproof606
cp "$target/release/realproof606" "$work/realproof606"
sha256sum "$work/realproof606" > "$work/binary.sha256"
cat "$work/binary.sha256"
