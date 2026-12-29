#!/bin/sh
# Owner only. Fresh build output in sibling scratch. Never run a workload here.
set -eu
umask 077
kit=$1
name=$2
cd "$(dirname "$0")"
k=$(pwd -P)
d=$(cd ../.. && pwd -P)
case "$name" in
    */*|*..*|"") exit 2 ;;
    sipcross454-*) ;;
    *) exit 2 ;;
esac
test "$(/usr/bin/shasum -a 256 SHA256SUMS | cut -d ' ' -f 1)" = "$kit"
/usr/bin/shasum -a 256 -c SHA256SUMS
b="$d/$name"
mkdir -m 700 "$b"
printf '%s\n' "$kit" >"$b/kit"
cp "$d/sipcli426/tree" "$b/tree"
python3.12 -IBS -Werror pins.py "$kit" >"$b/source"
export RUSTUP_TOOLCHAIN=1.100.0 CARGO_NET_OFFLINE=true CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2
export CARGO_TARGET_DIR="$b/target"
unset RUSTFLAGS RUSTC_WRAPPER RUSTC_WORKSPACE_WRAPPER RUSTC CARGO_ENCODED_RUSTFLAGS
{
    date -u
    uname -srm
    sw_vers
    /usr/sbin/sysctl -n hw.memsize hw.ncpu machdep.cpu.brand_string
    rustc -Vv
    cargo -V
    printf '%s\n' "$CARGO_TARGET_DIR" "$RUSTUP_TOOLCHAIN" "$CARGO_BUILD_JOBS"
} >"$b/machine"
stage() {
    rc=0
    cargo "$1" --offline --locked --release --manifest-path "$k/native/Cargo.toml" \
        --features owned --bin wdbench-ids >"$b/$1.log" 2>&1 || rc=$?
    printf '%s\n' "$rc" >"$b/$1.rc"
    test "$rc" -eq 0
}
stage test
stage build
python3.12 -IBS -Werror pins.py "$kit" >"$b/source.after"
cmp "$b/source" "$b/source.after"
cd "$b"
/usr/bin/shasum -a 256 kit tree machine source source.after test.log test.rc build.log build.rc \
    target/release/wdbench-ids >SHA256SUMS
/usr/bin/shasum -a 256 SHA256SUMS
