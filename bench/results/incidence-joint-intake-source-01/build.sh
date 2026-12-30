#!/bin/bash
# A fresh optional native reconstruction. No graph is read or launched here.
set -euo pipefail
umask 077
if [[ "$#" != 4 ]]; then
    echo 'usage: bash build.sh KITPIN RESULTS FEEDER_SEG FRESH_BUILD' >&2
    exit 64
fi
kit=$(cd "$(dirname "$0")" && pwd -P)
results=$(cd "$2" && pwd -P)
feed=$(cd "$3" && pwd -P)
mkdir "$4"
out=$(cd "$4" && pwd -P)
export TMPDIR="$out" RUSTUP_TOOLCHAIN=1.100.0 RUSTUP_AUTO_INSTALL=0
python3.12 -IBS -Werror "$kit/release.py" --pin "$1" --results "$results" restore "$out/src"
control="$out/src/control"
PYTHON=python3.12 bash "$results/incidence-coarse-source-01/verify.sh" --stage "$out/core"
bash "$control/build.sh" - "$results/incidence-reversible-01" "$out/core" "$out/guard"
opts=(--edition 2024 -Dwarnings -Ccodegen-units=1 -Coverflow-checks=yes -O)

# Compare status and diagnostics at the original refusal boundaries, retaining all logs.
intake_step() {
    local name=$1 expect=$2 code=0
    shift 2
    printf '%s\n' "$@" >"$run/$name.argv"
    "$@" >"$run/$name.out" 2>"$run/$name.err" || code=$?
    printf '%s\n' "$code" >"$run/$name.rc"
    if [[ "$code" != "$expect" ]]; then
        echo "unexpected exit $code for $run/$name" >&2
        exit 1
    fi
}
for rev in 01 02 03; do
    cd "$out/src/revision-$rev"
    run="$out/attempt-$rev"
    mkdir "$run"
    shasum -a 256 -c SHA256SUMS >"$run/checked"
    rustc +1.100.0 -vV >"$run/flags"
    expected=0
    if [[ "$rev" == 01 ]]; then expected=1; fi
    intake_step compile "$expected" rustc +1.100.0 "${opts[@]}" --test src/main.rs -o "$run/unit"
    if [[ "$rev" == 01 ]]; then
        for code in E0365 E0603 E0624; do grep -q "$code" "$run/compile.err"; done
        continue
    fi
    intake_step unit-tests 0 "$run/unit"
    grep -q '3 passed; 0 failed' "$run/unit-tests.out"
    mkdir "$run/toy"
    cp src/*.rs "$run/toy/"
    cp -R src/census "$run/toy/"
    python3.12 -IBS -Werror "$control/fixture.py" --plan >"$run/toy/plan.tsv"
    intake_step toybuild 0 rustc +1.100.0 "${opts[@]}" "$run/toy/main.rs" -o "$run/fixture"
    intake_step fixture-run 0 python3.12 -IBS -Werror "$control/fixture.py" \
        "$run/fixture" "$out/guard/readback" "$run/test"
    cmp "$run/fixture-run.out" "$out/guard/test.json"
    intake_step final 0 rustc +1.100.0 "${opts[@]}" src/main.rs -o "$run/coarse"
    expected=0
    if [[ "$rev" == 02 ]]; then expected=1; fi
    intake_step lint "$expected" clippy-driver "${opts[@]}" --test src/main.rs -o "$run/lint"
    if [[ "$rev" == 02 ]]; then
        grep -q 'manual_checked_ops' "$run/lint.err"
        grep -q 'manual_is_multiple_of' "$run/lint.err"
    fi
done
cd "$out/guard/bin"
cp "$feed/hdt-pso" "$feed/triplelight-import-hdt" .
shasum -a 256 hdt-pso triplelight-import-hdt coarse >SHA256SUMS
cmp SHA256SUMS "$kit/history/control.sha256"
cd "$out/attempt-03"
printf '%s  coarse\n' 463ec3a1bab02e12d6a30b1008446c693cc64058ec87e4e573089dafb4243556 | shasum -a 256 -c -
echo 'All three revision boundaries and enrolled executables matched.'
