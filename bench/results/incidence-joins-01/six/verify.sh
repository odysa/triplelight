#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
export RUSTUP_TOOLCHAIN=1.100.0
compiler=${RUSTC:-rustc}
case "$("$compiler" --version)" in
    "rustc 1.100.0 "*) ;;
    *) echo 'Expected rustc 1.100.0' >&2
       exit 1 ;;
esac
scratch=$(mktemp -d "${TMPDIR:-/tmp}/rectsix.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT
export TMPDIR="$scratch"
"$compiler" --edition=2024 -Ccodegen-units=1 -Dwarnings compare.rs -o "$scratch/compare"
"${PYTHON:-python3}" -IBS -Werror tests.py "$scratch/compare"
