#!/usr/bin/env bash
# Replay the private-data commitments. Solve and check the public inputs anew.
set -euo pipefail
cd "$(dirname "$0")"
python_bin=${PYTHON:-python3}
for packet in . proof methods
do
    (cd "$packet" && shasum -a 256 -c SHA256SUMS)
done
node proof/trim.js | cmp - proof/trim.json
"$python_bin" -IBS -Werror replay.py --self-test

scratch=$(mktemp -d)
scratch=$(cd "$scratch" && pwd -P)
trap 'rm -rf -- "$scratch"' EXIT
cd methods
rustc --edition 2024 -O -C codegen-units=1 -D warnings src/main.rs -o "$scratch/study"
validate() {
    local name=$1 source=$2
    shift 2
    local stage="$scratch/$name"
    mkdir "$stage"
    "$scratch/study" build "$stage/images" "$source" > "$stage/build.tsv"
    "$scratch/study" qualify "$stage/images" "$source" "$stage/site" "$stage/audit.tsv"
    "$python_bin" -IBS -Werror verify.py "$source" "$stage/site" "$stage/audit.tsv" "$@" > "$stage/report"
    cmp "$name.expected" "$stage/report"
    cat "$stage/report"
}
validate smoke smoke.tsv --enumerate
"$python_bin" -IBS -Werror fixture.py "$scratch/graphs.tsv"
validate fixture "$scratch/graphs.tsv"
if [[ ${1-} = --exhaustive ]]; then
    "$python_bin" -IBS -Werror verify.py "$scratch/graphs.tsv" "$scratch/fixture/site" \
        "$scratch/fixture/audit.tsv" --enumerate > "$scratch/full"
    { cat fixture.expected; echo "Independent online work and exact prefix optima agree"; } | cmp - "$scratch/full"
fi
