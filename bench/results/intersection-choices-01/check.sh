#!/usr/bin/env bash
# Verify the archived answers and the subset of process evidence retained here.
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c SHA256SUMS >/dev/null
else
  shasum -a 256 -c SHA256SUMS >/dev/null
fi
py="${PYTHON:-python3}"
"$py" -IB -W error verify.py "$work/tables" >"$work/summary.json"
cmp summary.json "$work/summary.json"
for file in cases.tsv logical.tsv contrasts.tsv; do
  cmp "$file" "$work/tables/$file"
done
"$py" -IB -W error check_controls.py >"$work/controls.txt"
cmp controls.txt "$work/controls.txt"
echo 'Verified both graphs, all 142 answer bodies and the stale-result controls.'
