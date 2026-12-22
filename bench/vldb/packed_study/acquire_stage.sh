#!/usr/bin/env bash
# Run from the repository root. No edits to the production tree or manifest.
set -euo pipefail
if [ "$#" -ne 1 ]; then
    echo "usage: bash bench/vldb/packed_study/acquire_stage.sh NEW_DIRECTORY" >&2
    exit 2
fi
out=$1
src=bench/vldb/packed_study
mkdir -m 700 "$out"
git archive HEAD -- Cargo.toml Cargo.lock rust-toolchain.toml crates src vendor | tar -x -C "$out"
reader="$out/crates/triplelight-storage/src/disk_index/reader"
cp "$src/acquire_probe.rs" "$reader/acquire_probe.rs"
cp -R "$src/acquire_probe" "$reader/acquire_probe"
cat >> "$reader.rs" <<'RUST'

#[cfg(all(test, feature="pos-vectored", target_pointer_width="64",
          any(target_os="linux", target_os="macos")))]
mod acquire_probe;
RUST
