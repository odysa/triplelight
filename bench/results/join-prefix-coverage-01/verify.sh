#!/usr/bin/env bash
# No network, no engine builds and no external graph in the default path.
set -euo pipefail
case "$#:${1:-}" in
    0:) ;;
    2:raw) input=$2
           [[ $input = /* ]] || input="$PWD/$input" ;;
    *) echo 'usage: bash verify.sh [raw SPO]' >&2; exit 2 ;;
esac
cd "$(dirname "$0")"
export PYTHON="${PYTHON:-python3}"
"$PYTHON" -IBS -Werror check.py
scratch=$(mktemp -d "${TMPDIR:-/tmp}/prefix-coverage.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
export TMPDIR="$scratch"
if [[ -n ${SYNTH_JDK:-} || -n ${SYNTH_LIB:-} ]]; then
    "$PYTHON" -IBS -Werror source/tests.py --jdk "${SYNTH_JDK:?}" --lib "${SYNTH_LIB:?}"
else
    "$PYTHON" -IBS -Werror source/tests.py
fi
bash study/verify.sh "$scratch/study"
rustfmt --edition 2024 --check audit/main.rs
rustc --edition 2024 -Dwarnings -O -Coverflow-checks=on -Ccodegen-units=1 audit/main.rs -o "$scratch/scc"
"$PYTHON" -IBS -Werror study/oracle.py "$scratch/scc" > "$scratch/scc.json"
cmp "$scratch/scc.json" study/evidence/oracle.json
echo 'Both classifiers match all 57,008 oracle inputs. All 57 disclosed displacement cases pass.'
if [[ $# -eq 0 ]]; then
    echo 'Graph replay skipped. Supply raw SPO to verify the census against the source.'
    exit 0
fi

"$PYTHON" -IBS -Werror derive.py raw "$input" > "$scratch/raw.json"
cmp "$scratch/raw.json" controls/raw.json
"$scratch/study/profiles" raw "$input" > "$scratch/bands.tsv"
cmp "$scratch/bands.tsv" study/evidence/census.tsv
"$scratch/scc" raw "$input" "$scratch/native.tsv" > "$scratch/scc.tsv"
cmp "$scratch/scc.tsv" study/evidence/census.tsv
cmp "$scratch/native.tsv" displacements.tsv
"$PYTHON" -IBS -Werror witnesses.py "$input" "$scratch/python.tsv"
cmp "$scratch/python.tsv" displacements.tsv
echo 'Both raw classifiers reproduce all 210 census records. Both witness streams match.'
