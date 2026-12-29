#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "$#" -ne 0 ]; then
    echo 'usage: sh replay.sh' >&2
    exit 2
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
run() { "${PYTHON:-python3}" -IBS -Werror "$@"; }
run verify.py certificates.jsonl > "$tmp/report"
cmp report.json "$tmp/report"
run generate.py > "$tmp/generated"
cmp certificates.jsonl "$tmp/generated"
run tests.py certificates.jsonl > "$tmp/checks"
cmp checks.txt "$tmp/checks"
run denominators.py > "$tmp/denominators"
cmp denominators.txt "$tmp/denominators"
cat "$tmp/checks" "$tmp/denominators" "$tmp/report"
