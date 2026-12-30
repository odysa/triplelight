#!/bin/bash
# Fresh source reconstruction. No import or timed run.
set -euo pipefail
umask 077
[[ $# == 3 ]] || { echo 'usage: bash build.sh LOCAL_REPO BENCH_RESULTS NEW_WORKSPACE' >&2; exit 2; }
K=$(cd "$(dirname "$0")" && pwd -P)
REPO=$(cd "$1" && pwd -P)
R=$(cd "$2" && pwd -P)
A="$R/incidence-direct-01"
C="$R/incidence-reversible-01"
P=python3.12
"$P" -IBS -Werror "$K/release.py" --results "$R" check
(cd "$A" && shasum -a 256 -c SHA256SUMS >/dev/null)
(cd "$C" && shasum -a 256 -c SHA256SUMS >/dev/null)
mkdir -m 700 "$3"
W=$(cd "$3" && pwd -P)
"$P" -IBS -Werror "$K/release.py" --results "$R" restore "$W/sources"
S="$W/sources"
for py in python3.12 python3.14
do
    "$py" -IBS -Werror "$S/seg/tests.py"
    "$py" -IBS -Werror "$S/held/driver/tests.py" "$C/evidence/frames.tsv"
    "$py" -IBS -Werror "$S/held/project.py" "$C/evidence/frames.tsv" | cmp - "$S/held/driver/forecast.json"
done
PYTHON="$P" bash "$A/source/rebuild.sh" "$REPO" "$R" "$W/base" >"$W/base.log" 2>&1
export CARGO_NET_OFFLINE=true CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2
export CARGO_TARGET_DIR="$W/target" RUSTUP_TOOLCHAIN=1.100.0
rustc -vV >"$W/compiler"
(
    cd "$W/base/direct"
    shasum -a 256 -c "$S/feeder/base.sha256" >"$W/before.txt"
    patch -f -F 0 -p1 <"$S/feeder/pipeline.patch"
    shasum -a 256 -c "$S/feeder/complete.sha256" >"$W/patched.txt"
    cargo test --offline --locked --manifest-path bench/vldb/hdt/Cargo.toml >"$W/tests.log" 2>&1
    cargo build --offline --release --locked --manifest-path bench/vldb/hdt/Cargo.toml \
        --bin triplelight-import-hdt --bin hdt-pso >"$W/release.log" 2>&1
    shasum -a 256 -c "$S/feeder/complete.sha256" >"$W/after.txt"
)
mkdir "$W/seg" "$W/held" "$W/held/bin"
cp "$W/base/run/bin/rect" "$W/seg/"
cp "$CARGO_TARGET_DIR"/release/{hdt-pso,triplelight-import-hdt} "$W/seg/"
cp "$W/seg"/{hdt-pso,triplelight-import-hdt} "$W/held/bin/"
compile_intake() {
    rustc --edition 2024 -Dwarnings -Ccodegen-units=1 -Coverflow-checks=yes -O "$@"
}
(
    cd "$S/held"
    compile_intake --test src/main.rs -o "$W/held/tests"
    "$W/held/tests" --test-threads=1 >"$W/held/tests.log"
    compile_intake src/main.rs -o "$W/held/bin/held"
    compile_intake "$C/src/main.rs" -o "$W/held/census"
    "$P" -IBS -Werror compare.py "$W/held/bin/held" "$W/seg/rect" "$W/held/census" "$W/toy" \
        >"$W/compare.json"
)
(cd "$W/held" && shasum -a 256 census >readback.sha256)
(cd "$W/seg" && shasum -a 256 rect hdt-pso triplelight-import-hdt >SHA256SUMS)
(cd "$W/held/bin" && shasum -a 256 hdt-pso triplelight-import-hdt held >SHA256SUMS)
# Fresh manifests cover binaries only. Never copy archived log hashes over a new build.
head -n 3 "$K/manifests/seg.txt" | cmp - "$W/seg/SHA256SUMS"
cmp "$K/manifests/held.txt" "$W/held/bin/SHA256SUMS"
shasum -a 256 "$W/seg/SHA256SUMS" "$W/held/bin/SHA256SUMS"
