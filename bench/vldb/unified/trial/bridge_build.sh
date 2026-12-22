#!/usr/bin/env bash
# Run at the root of a full clone with the registered evidence refs fetched.
set -euo pipefail
out=${1:?fresh build directory}
mkdir "$out"
out=$(cd "$out" && pwd)
suite="$out/tools"
src="$out/src"
repo=$PWD
u=bench/vldb/unified
mkdir "$src" "$suite"
feed=8077ba8e5d3a2ec508d2e46b695792d1d4b1b01a
succinct=f3e80903be28cf285217d86b60225535b31eb667
reader=7e2aecd9e6a509501c6e39210ce6b164aba35432
tile=7a7f4a1b5226a23bf9905a7292fdd1ada1b3e548
grammar=cc7bd624bd08d3350ec201d1d0066903d3bd9e88
for r in "$feed" "$succinct" "$reader" "$tile" "$grammar"; do
    git rev-parse --verify "$r^{commit}" >> "$out/revisions"
    test "$(git rev-parse "$r:$u/contract.rs")" = 4a8cd2f4509fc80f06f7bb843084740af1965a4b
done
git archive "$feed" Cargo.toml Cargo.lock rust-toolchain.toml README.md src vendor crates "$u/production" "$u/contract.rs" | tar -C "$src" -xf -
git archive "$succinct" "$u/succinct" | tar -C "$src" -xf -
git archive "$reader" "$u/trial/succinct_replay.rs" | tar -C "$src" -xf -
git archive "$tile" "$u/adaptive" "$u/operations.rs" "$u/permutations.rs" | tar -C "$src" -xf -
git archive "$grammar" "$u/radical" | tar -C "$src" -xf -

export CARGO_TARGET_DIR="$out/target"
cd "$src"
rustc +1.100.0 -Vv >"$out/toolchain"
cargo +1.100.0 build --locked --release --bin triplelight
cargo +1.100.0 build --locked --release --manifest-path "$u/production/Cargo.toml" --bin production-feed
cp "$CARGO_TARGET_DIR/release/triplelight" "$CARGO_TARGET_DIR/release/production-feed" "$suite/"
cd "$u"
function compile_physical_worker {
    rustc +1.100.0 --edition=2021 -O -Dwarnings -Ccodegen-units=1 -Coverflow-checks=on "$1" -o "$suite/$2"
}
compile_physical_worker succinct/stream.rs stream
compile_physical_worker trial/succinct_replay.rs d-replay
compile_physical_worker adaptive/panel.rs tile
compile_physical_worker radical/study/ingest.rs ingest
compile_physical_worker radical/study/replay.rs f-replay
compile_physical_worker radical/study/fixtures/census.rs census

cd "$repo"
point=ac5b37e530b54b30217545d0b83427135597aecd
test "$(git rev-parse "$point:$u/contract.rs")" = 4a8cd2f4509fc80f06f7bb843084740af1965a4b
git rev-parse --verify "$point^{commit}" >> "$out/revisions"
mkdir "$out/points"
git archive "$point" "$u/contract.rs" "$u/radical" | tar -C "$out/points" -xf -
rustc +1.100.0 --edition=2021 -O -Dwarnings -Ccodegen-units=1 -Coverflow-checks=on \
    --cfg 'feature="footprint"' "$out/points/$u/radical/study/points.rs" -o "$suite/points"
