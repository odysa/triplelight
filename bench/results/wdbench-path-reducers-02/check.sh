#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python="${PYTHON:-python3}"
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
if command -v sha256sum >/dev/null 2>&1; then
    verify=(sha256sum -c -)
else
    verify=(shasum -a 256 -c -)
fi
(
    cd records
    printf '%s  %s\n' a88c63201df729e9ef3bf7250e761466501f445c5918a6ee7edf6fee21f73e6d SHA256SUMS | "${verify[@]}"
    "${verify[@]}" < SHA256SUMS
    "$python" -IBS -Werror replay.py --self-test --pin a88c63201df729e9ef3bf7250e761466501f445c5918a6ee7edf6fee21f73e6d
)
(
    cd controls
    printf '%s  %s\n' 17b7feeed083ab1602061e9c1f525ad46c5bf9623bb8424c9fbe2b4affd9df00 SHA256SUMS 41404fc8881487a46af61850c44297e51fa8a8c34e773bfaaff4ee38b8da0f21 frozen/registration.json | "${verify[@]}"
    "${verify[@]}" < SHA256SUMS
    "$python" -IBS -Werror analyse.py "$scratch/tables"
    diff -qr tables "$scratch/tables"
    "$python" -IBS -Werror freeze.py check frozen
    "$python" -IBS -Werror score.py --self-test
)
