#!/bin/bash
# Offline standalone preflight. No HDT, installed crates or prior graph needed.
set -euo pipefail
umask 077
[[ $# == 3 ]] || { echo 'build.sh OLD_BIN CENSUS_KIT NEW_BUILD' >&2; exit 64; }
kit=$(cd "$(dirname "$0")" && pwd -P)
old=$(cd "$1" && pwd -P)
ref=$(cd "$2" && pwd -P)
mkdir "$3"
b=$(cd "$3" && pwd -P)
export TMPDIR="$b" RUSTUP_TOOLCHAIN=1.100.0
cd "$kit"
shasum -a 256 -c SHA256SUMS >"$b/source.log"
verify() {
    (cd "$1" && printf '%s  SHA256SUMS\n' "$2" | shasum -a 256 -c - && shasum -a 256 -c SHA256SUMS)
}
verify "$old" 5f70ab1dfa022aa0ef521ba62b643fc1a73d716a01d7b5b562974be99ddcd89b >"$b/feed.log"
verify "$ref" f3199f22bc9345622ff4f2ed500866986ea76d045b4a008e8d6b8a9cfefab44d >"$b/census.log"
for py in python3.12 python3.14; do
    "$py" -IBS -Werror driver/tests.py "$ref/evidence/frames.tsv" >"$b/$py.tests"
    "$py" -IBS -Werror project.py "$ref/evidence/frames.tsv" | cmp - driver/forecast.json
done
rustc -vV >"$b/toolchain.txt"
grep -q '^release: 1\.100\.0$' "$b/toolchain.txt"
compile() {
    nice -n 15 rustc --edition 2024 -Dwarnings -Ccodegen-units=1 -Coverflow-checks=yes -O "$@"
}
mkdir "$b/bin"
cp "$old/hdt-pso" "$old/triplelight-import-hdt" "$b/bin"
compile --test src/main.rs -o "$b/check"
"$b/check" --test-threads=1 >"$b/check.log"
compile src/main.rs -o "$b/bin/held"
compile "$ref/src/main.rs" -o "$b/census"
python3.12 -IBS -Werror compare.py "$b/bin/held" "$old/rect" "$b/census" "$b/toy" >"$b/compare.json"
cd "$b"
shasum -a 256 census >readback.sha256
cd "$b/bin"
shasum -a 256 hdt-pso triplelight-import-hdt held >SHA256SUMS
grep -E '  (hdt-pso|triplelight-import-hdt)$' "$old/SHA256SUMS" | shasum -a 256 -c -
shasum -a 256 SHA256SUMS
