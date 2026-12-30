#!/bin/sh
# Rebuild in a fresh path without relying on a Git checkout.
set -eu
umask 077
if [ "$#" -ne 2 ]; then
    echo 'usage: sh build.sh SOURCE NEW_WORK' >&2
    exit 2
fi
kit=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
source_tree=$(CDPATH='' cd "$1" && pwd -P)
mkdir "$2"
work=$(CDPATH='' cd "$2" && pwd -P)
mkdir "$work/src"
export TMPDIR="$work"
(
    cd "$kit"
    shasum -a 256 -c SHA256SUMS
)
copy_source() {
    cd "$source_tree"
    echo "93d989c79281434211936531947a8eabcc320cca76ea3131305bfba64d4a4401  SHA256SUMS" | shasum -a 256 -c -
    shasum -a 256 -c SHA256SUMS
    cp SHA256SUMS "$work/src/"
    while read -r hash file; do
        mkdir -p "$work/src/$(dirname "$file")"
        cp "$file" "$work/src/$file"
    done < SHA256SUMS
}
(copy_source)
cd "$work"
rust=${RUSTC:-rustc}
"$rust" -Vv
compile() {
    "$rust" --edition=2024 -Dwarnings -Copt-level=2 -Ccodegen-units=1 -Cdebuginfo=0 -Coverflow-checks=on "$@"
}
compile src/main.rs -o previous
(
    cd src
    patch -f -F 0 -p1 < "$kit/stream.diff"
    echo "e6d1b94df6260da853f7ec77e55a0a5cca972f9ad9ebf8b8d4bb359c91d05208  SHA256SUMS" | shasum -a 256 -c -
    shasum -a 256 -c SHA256SUMS
)
compile --test src/main.rs -o unit
./unit --test-threads=1
compile src/main.rs -o rect
shasum -a 256 previous rect unit > programs.sha256
"${PYTHON:-python3}" -IBS -Werror "$kit/verify.py" previous rect > replay.json
cmp replay.json "$kit/expected.json"
cat replay.json
