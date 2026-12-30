#!/bin/sh
# Reconstruct the standalone Rust tree without building or touching a graph.
set -eu
umask 077
[ "$#" = 2 ] || { echo "usage: sh restore.sh READER_SOURCE NEW_DIRECTORY" >&2; exit 2; }
kit=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
src=$(CDPATH='' cd "$1" && pwd -P)
(cd "$kit" && shasum -a 256 -c SHA256SUMS)
mkdir "$2"
dest=$(CDPATH='' cd "$2" && pwd -P)
export TMPDIR="$dest"
(
    cd "$src"
    echo "38fadfab01cf7405e72768967a531f77b7f9d034d9c805d250ade199fd8feccc  SHA256SUMS" |
        shasum -a 256 -c -
    shasum -a 256 -c SHA256SUMS
    cp SHA256SUMS "$dest/"
    while read -r hash path; do
        mkdir -p "$dest/$(dirname "$path")"
        cp "$path" "$dest/$path"
    done < SHA256SUMS
)
cd "$dest"
patch -f -F 0 -p1 < "$kit/all.diff"
echo "404628142b5aaba1d0562e223f72fb59ec52da0f7f87bf0b8938400242b50ff5  SHA256SUMS" |
    shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
