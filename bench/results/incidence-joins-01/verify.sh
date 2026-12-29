#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
py=${PYTHON:-python3}
rust=${RUSTC:-rustc}
scratch=$(mktemp -d "${TMPDIR:-/tmp}/triplelight-check.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT
export TMPDIR="$scratch"
"$rust" -Vv
flags=(--edition=2024 -Copt-level=2 -Coverflow-checks=on -Dwarnings)
"$rust" "${flags[@]}" --test src/main.rs -o "$scratch/unit"
"$scratch/unit" --test-threads=1
"$rust" "${flags[@]}" src/main.rs -o "$scratch/rect"
"$py" -IBS -Werror replay.py "$scratch/rect" "$@"
"$py" -IBS -Werror graphs/test_rect.py
"$py" -IBS -Werror pair/tests.py
"$py" -IBS -Werror reader/tests.py
"$py" -IBS -Werror orientation/check.py
"$py" -IBS -Werror refinement/checks.py
PYTHON="$py" sh six/verify.sh
