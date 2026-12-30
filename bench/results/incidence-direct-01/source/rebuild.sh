#!/bin/bash
# Recreate the source trees, compile and test. Never run an import here.
set -euo pipefail
umask 077
if [ "$#" != 3 ]; then
    echo 'usage: bash source/rebuild.sh LOCAL_REPOSITORY BENCH_RESULTS NEW_DIRECTORY' >&2
    exit 2
fi
K=$(cd "$(dirname "$0")" && pwd -P)
REPO=$(cd "$1" && pwd -P)
RESULTS=$(cd "$2" && pwd -P)
PY=${PYTHON:-python3.12}
"$PY" -IBS -Werror "$K/../audit.py" --references "$RESULTS" > /dev/null
if env | cut -d= -f1 | grep -E '^TL_|^TRIPLELIGHT_|^RUSTFLAGS$|^CARGO_PROFILE_RELEASE|^CARGO_ENCODED_RUSTFLAGS$'; then
    echo 'Use an environment without overrides.' >&2
    exit 1
fi
mkdir "$3"
W=$(cd "$3" && pwd -P)
mkdir "$W/direct" "$W/run" "$W/run/bin" "$W/run/bin/logs"
X="$W/run/bin/logs"
export CARGO_NET_OFFLINE=true CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2 CARGO_TARGET_DIR="$W/target"
revision=37569c4438a9cfeb98b6551814b034a64def9c1c
git -C "$REPO" archive --format=tar "$revision" | tar -xf - -C "$W/direct"
(
    cd "$W/direct"
    mkdir -p bench/vldb/hdt/src/bin/hdt-pso
    patch -f -F 0 -p1 < "$K/combined.diff"
    shasum -a 256 -c "$K/direct-tree.sha256" > "$W/source-check.txt"
    rustc +1.100.0 -vV
    cargo +1.100.0 -V
    uname -mr
    shasum -a 256 Cargo.lock bench/vldb/hdt/Cargo.lock bench/vldb/hdt/Cargo.toml
) > "$X/platform"
"$PY" -IBS -Werror "$RESULTS/incidence-history-01/restore.py" "$W/history"
cp -R "$W/history/src13" "$W/rect"
run_stage() {
    local label="$1" code=0
    shift
    "$@" >"$X/$label.log" 2>&1 || code=$?
    printf '%s\n' "$code" >"$X/$label.rc"
    if [ "$code" -ne 0 ]; then
        tail -25 "$X/$label.log" >&2
        return "$code"
    fi
}
(
    cd "$W/rect"
    mkdir segment
    patch -f -F 0 -p1 < "$RESULTS/incidence-segments-01/segment.diff"
    cmp SHA256SUMS "$K/rect.sha256"
    shasum -a 256 -c SHA256SUMS
    run_stage testrect rustc +1.100.0 --edition 2024 -O --test main.rs -o "$W/rect-test"
    run_stage recttest "$W/rect-test" --test-threads=1
    run_stage rect rustc +1.100.0 --edition 2024 -O main.rs -o "$W/run/bin/rect"
)
(
    cd "$W/direct"
    run_stage hdt cargo +1.100.0 build --offline --locked --release \
        --manifest-path bench/vldb/hdt/Cargo.toml --bin hdt-pso --bin triplelight-import-hdt
    shasum -a 256 -c "$K/direct-tree.sha256" > "$W/postbuild-check.txt"
)
cp "$CARGO_TARGET_DIR"/release/{hdt-pso,triplelight-import-hdt} "$W/run/bin/"
cd "$W/run/bin"
shasum -a 256 rect hdt-pso triplelight-import-hdt logs/* > SHA256SUMS
shasum -a 256 -c SHA256SUMS
shasum -a 256 SHA256SUMS
