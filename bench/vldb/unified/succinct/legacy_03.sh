#!/usr/bin/env bash
# Run from a clone containing the historical benchmark writer.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
cd "$here"
root=$(git rev-parse --show-toplevel)
cd "$root"
writer=a44025e88490064349b08208b640163865b54dde
reader=${1:-HEAD}
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
u=bench/vldb/unified/succinct
for stage in writer reader; do
  dir="$scratch/$stage"
  mkdir "$dir"
  git archive "${!stage}" -- bench/vldb/unified/contract.rs "$u/*.rs" | tar -xf - -C "$dir"
  cp "$here/legacy_03.rs" "$dir/$u/legacy_03.rs"
  feature=ordinary
  if [[ "$stage" == reader ]]; then feature=latest; fi
  rustc +1.100.0 --edition=2021 -Dwarnings -Copt-level=1 -Ccodegen-units=1 \
    --cfg 'feature="'$feature'"' "$dir/$u/legacy_03.rs" -o "$dir/check"
done
for cuts in span off; do
  file="$scratch/$cuts-v03.img"
  echo "CUTS=$cuts writer"
  env -i TL_SUCCINCT_CUTS="$cuts" "$scratch/writer/check" "$file"
  shasum -a256 < "$file"
  for intervention in off bulk reverse monotone joint; do
    echo "CUTS=$cuts $intervention"
    case "$intervention" in reverse|joint) pipe=paid;; *) pipe=off;; esac
    case "$intervention" in monotone|joint) frontier=131072;; *) frontier=off;; esac
    if [[ "$intervention" == off ]]; then sweep=off; else sweep=large; fi
    env -i TL_SUCCINCT_CUTS="$cuts" TL_SUCCINCT_SWEEP="$sweep" \
      TL_SUCCINCT_SWEEP_MIB=1792 TL_SUCCINCT_WIDE=pages TL_SUCCINCT_FORK_SCAN=merge \
      TL_SUCCINCT_SELECT=table TL_SUCCINCT_ROUTE=fan TL_SUCCINCT_SPILL=pair \
      TL_SUCCINCT_POS=compact TL_SUCCINCT_SOURCE=bounded TL_SUCCINCT_PREFIX=window \
      TL_SUCCINCT_REVERSE_PIPE="$pipe" TL_SUCCINCT_MONOTONE="$frontier" \
      "$scratch/reader/check" "$file"
  done
done
