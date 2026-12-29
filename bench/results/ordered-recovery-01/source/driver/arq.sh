#!/bin/bash
# Optional separate correctness replay. Do not overlap with measurements.
set -euo pipefail
set -C
umask 077
[[ $# == 1 && ! -e "$1" && ! -L "$1" ]]
K=$(cd "$(dirname "$0")" && pwd -P)
check=$1
py=("${PG339_PYTHON:-python3.12}" -IBS -Werror)
(cd "$K" && shasum -a 256 -c SHA256SUMS)
"${py[@]}" "$K/arq.py" prepare "$check"
"${py[@]}" "$K/arq.py" paths > "$check/paths.txt"
java=$(head -n 1 "$check/paths.txt")
classpath=$(tail -n 1 "$check/paths.txt")
rc=0
"$java" -XX:ActiveProcessorCount=1 -Xmx1g -cp "$classpath" \
  "$check/RankReplay.java" "$check/inputs" "$check/arq" \
  > "$check/java.out" 2> "$check/java.err" || rc=$?
printf '%s\n' "$rc" > "$check/java.rc"
[[ "$rc" == 0 ]]
"${py[@]}" "$K/arq.py" verify "$check" > "$check/checked.json"
cat "$check/checked.json"
(cd "$check" && shasum -a 256 RankReplay.java java.out java.err java.rc checked.json \
  source.json inputs/requests.tsv arq/complete arq/status.tsv > SHA256SUMS && shasum -a 256 SHA256SUMS)
