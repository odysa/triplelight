#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# != 1 ]]; then echo 'usage: bash writer.sh NEW_WORK' >&2; exit 2; fi
kit=$(cd "$(dirname "$0")" && pwd -P)
mkdir "$1"
work=$(cd "$1" && pwd -P)
export TMPDIR="$work"
export PYTHON=${PYTHON:-python3}
(
    cd "$kit"
    shasum -a 256 -c SHA256SUMS
    echo '187f20d431ee89403b1461c1ff7ddda1a876fe785d1367c7ce0c7c661f44751a  ../incidence-reader-01/build.sh' | shasum -a 256 -c -
    "$PYTHON" -IBS -Werror ../incidence-history-01/restore.py "$work/history"
)
# Recreate the streaming baseline, then use the published reader build unchanged.
(
    cd "$work/history/src13"
    mkdir segment
    patch_one() {
        local diff="$kit/../$1"
        printf '%s  %s\n' "$2" "$diff" | shasum -a 256 -c -
        patch -f -F 0 -p1 < "$diff"
    }
    patch_one incidence-segments-01/segment.diff d16ddedfb7c661a7827ced842d5a9efc997f28974e1c64a165695124d105942c
    patch_one incidence-stream-01/stream.diff c8fad4975ff531644f04de702df57d2c6f3642bfba4ddc8feb2780d1678fa683
)
sh "$kit/../incidence-reader-01/build.sh" "$work/history/src13" "$work/reader"
