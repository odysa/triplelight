#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
py=${PYTHON:-python3}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"$py" -IBS -Werror replay.py "$work/report"
diff -r expected "$work/report"
"$py" -IBS -Werror test_release.py
