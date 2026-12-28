#!/bin/sh
# Standard library only. Regenerate into an empty directory, verify byte for byte.
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
run() { "${PYTHON:-python3}" -IBS -Werror "$@"; }
run verify.py data > "$tmp/report"
cmp report.json "$tmp/report"
run tests.py data > "$tmp/checks"
cmp checks.txt "$tmp/checks"
run family/check.py
run compare.py data report.json > "$tmp/ablation"
cmp ablations.json "$tmp/ablation"
case "${1-}" in
    --search)
        run search.py "$tmp/regenerated"
        for name in prices search exclude mixtures; do
            cmp "data/$name.jsonl" "$tmp/regenerated/$name.jsonl"
        done
        ;;
    "") ;;
    *) echo 'usage: sh replay.sh [--search]' >&2; exit 2 ;;
esac
cat "$tmp/checks"
tail -15 "$tmp/report"
