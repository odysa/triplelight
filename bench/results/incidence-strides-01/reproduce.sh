#!/bin/sh
# With one argument run only the ten-predicate control. The second
# argument enables the complete registered source conversion.
set -eu
umask 077
[ "$#" = 1 ] || [ "$#" = 2 ] || { echo 'usage: reproduce.sh FRESH_WORK [STOCK_SEG]' >&2; exit 64; }
here=$(cd "$(dirname "$0")" && pwd -P)
export PYTHON=${PYTHON:-python3.12}
export RUSTUP_TOOLCHAIN=1.100.0
hist=$(cd "${TRIPLELIGHT_RESULTS:-$here/..}" && pwd -P)
export TRIPLELIGHT_RESULTS="$hist"
pub="$hist/incidence-reversible-01"
source_kit="$hist/incidence-coarse-source-01"
"$here/verify.sh"
mkdir "$1"
work=$(cd "$1" && pwd -P)
"$source_kit/verify.sh" --public "$pub" --stage "$work/core"
"$work/core/build.sh" "$pub" "$work/build"
"$source_kit/verify.sh" --public "$pub" --fixture "$work/build/tests"

seal() {
    "$PYTHON" -IBS -Werror -c 'import sys,hashlib,pathlib
print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$1"
}

trial() {
    "$PYTHON" -IBS -Werror "$here/acquire.py" "$@"
}

paired() {
    # Preserve a fully verified paired output that failed its RSS gate.
    # A failed structural or ordered check must stop the script.
    trial "$@" || { status=$?; [ "$status" = 3 ] || exit "$status"; }
}

if [ "$#" = 2 ]; then
    "$PYTHON" -IBS -Werror "$work/core/run.py" "$pub" "$work/build" "$2" "$work/baseline"
    pin=$(seal "$work/baseline/verified.json")
    "$source_kit/verify.sh" --public "$pub" --result "$work/baseline" --seal "$pin"
    printf '%s  baseline/verified.json\n' "$pin" >"$work/anchors.txt"
    set -- --seg "$2" --baseline "$work/baseline/image.coarse"
else
    set -- --tiny
fi
paired pair "$work/pair" --build "$work/build" "$@"
pin=$(seal "$work/pair/receipt.json")
printf '%s  pair/receipt.json\n' "$pin" >>"$work/anchors.txt"
paired check "$work/pair" --seal "$pin" --rehash
trial single "$work/single" --pair "$work/pair" --build "$work/build" "$@"
pin=$(seal "$work/single/receipt.json")
printf '%s  single/receipt.json\n' "$pin" >>"$work/anchors.txt"
trial check "$work/single" --seal "$pin"
cat "$work/anchors.txt"
