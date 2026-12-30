#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
kit=$(pwd -P)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
if [ -z "${SOURCE:-}" ]; then
    "${PYTHON:-python3}" -IBS -Werror ../incidence-history-01/restore.py "$work/history"
    SOURCE="$work/history/src13"
    (
        cd "$SOURCE"
        delta="$kit/../incidence-segments-01/segment.diff"
        echo "d16ddedfb7c661a7827ced842d5a9efc997f28974e1c64a165695124d105942c  $delta" | shasum -a 256 -c -
        mkdir segment
        patch -f -F 0 -p1 < "$delta"
        delta="$kit/../incidence-stream-01/stream.diff"
        echo "c8fad4975ff531644f04de702df57d2c6f3642bfba4ddc8feb2780d1678fa683  $delta" | shasum -a 256 -c -
        patch -f -F 0 -p1 < "$delta"
    )
fi
sh build.sh "$SOURCE" "$work/replay"
