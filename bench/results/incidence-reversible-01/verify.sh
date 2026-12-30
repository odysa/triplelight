#!/bin/sh
set -eu
umask 077
[ "$#" -eq 1 ] || { echo 'usage: verify.sh NEW_BUILD' >&2; exit 64; }
here=$(cd "$(dirname "$0")" && pwd -P)
py=${PYTHON:-python3.12}
mkdir "$1"
build=$(cd "$1" && pwd -P)
cd "$here"
if command -v sha256sum >/dev/null; then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
"$py" -IBS -Werror audit.py
export TMPDIR="$build"
export RUSTUP_TOOLCHAIN=1.100.0
rustc -vV >"$build/toolchain.txt"
grep -q '^release: 1\.100\.0$' "$build/toolchain.txt"
compile() {
    nice -n 15 rustc --edition 2024 -Dwarnings -Ccodegen-units=1 -Coverflow-checks=yes -O "$@"
}
compile --test src/main.rs -o "$build/check"
"$build/check" --test-threads=1
compile src/main.rs -o "$build/census"
"$py" -IBS -Werror test.py "$build" "$build/tests"
