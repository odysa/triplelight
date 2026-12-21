#!/usr/bin/env bash
# Reassemble the measured sources. Run from the root of a full Git checkout.
set -euo pipefail
umask 077
test "$#" = 1 && test -n "$1" || { echo "expected a new output directory" >&2; exit 2; }
mkdir "$1"
out=$(cd "$1" && pwd -P)
t="$out/tools"
mkdir "$t"
export RUSTUP_TOOLCHAIN=1.100.0
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$out/target}"
export CARGO_INCREMENTAL=0
rustc -Vv > "$out/toolchain"
u=bench/vldb/unified
base=5341b4e9419a76f09a6871b76b5bf91bc57850d2
stream=6f15cf8a6901229486261abf95f8fec07e39467b
checker=4f2b2951026d7f618420b77e25598fd144444542
pages=8ff04ca6de05235b0a4c439b69eaeff2a48ce239
feed=a2577cd77c8f468a55d6651c8edcc500993947de
printf '%s\n' "$base" "$stream" "$checker" "$pages" "$feed" > "$out/revisions"

assemble() {
    local rel=$1 src=$2 dest=$3
    shift 3
    test "$(git rev-parse "$rel:$u/contract.rs")" = "$(git rev-parse "$src:$u/contract.rs")"
    mkdir "$dest"
    git archive "$rel" "$@" | tar xf - -C "$dest"
    git archive "$src" "$u/succinct" ":!$u/succinct/results" | tar xf - -C "$dest"
    git show "$rel:$u/succinct/conformance.rs" > "$dest/$u/succinct/conformance.rs"
}
workspace=(Cargo.lock Cargo.toml rust-toolchain.toml src crates vendor bindings)
assemble "$base" "$stream" "$out/batch" "${workspace[@]}" bench/vldb/wdbench/src "$u" ":!$u/succinct"
assemble "$checker" "$pages" "$out/reader" "$u/contract.rs" "$u/operations.rs" "$u/verify.rs" \
    "$u/trial/succinct_replay.rs" "$u/trial/order_feed.rs"
mkdir "$out/feeds"
git archive "$feed" "${workspace[@]}" "$u/production" "$u/contract.rs" "$u/operations.rs" "$u/verify.rs" \
    | tar xf - -C "$out/feeds"

rust=(rustc --edition=2021 -Dwarnings -Ccodegen-units=1)
"${rust[@]}" -O "$out/batch/$u/succinct/stream.rs" -o "$t/stream"
"${rust[@]}" -O "$out/reader/$u/succinct/stream.rs" -o "$t/checked-stream"
for target in succinct_replay order_feed; do
    path="$out/reader/$u/trial/$target.rs"
    "${rust[@]}" --test -Copt-level=1 "$path" -o "$out/test-$target"
    "$out/test-$target" --test-threads=1 > "$out/$target.log"
    "${rust[@]}" -O -Coverflow-checks=on "$path" -o "$t/${target/_/-}"
done
for program in "$t/stream" "$t/checked-stream"; do
    for n in 100000000 1253567798; do
        "$program" preflight "$n" 92498623 22528
    done
    if "$program" preflight 1253567798 92498623 16384 > "$program.rejection" 2>&1; then
        echo "accepted undersized grant" >&2
        exit 1
    fi
    grep -q 'array grant exceeded' "$program.rejection"
done
cargo build --release --locked --manifest-path "$out/batch/$u/trial/Cargo.toml" --bin relation-trial
cp "$CARGO_TARGET_DIR/release/relation-trial" "$t/relation-trial"
cargo build --release --locked --manifest-path "$out/feeds/$u/production/Cargo.toml" --bin production-feed
cp "$CARGO_TARGET_DIR/release/production-feed" "$t/production-feed"
(cd "$t"; shasum -a256 relation-trial stream checked-stream order-feed succinct-replay production-feed) > "$out/checks"
