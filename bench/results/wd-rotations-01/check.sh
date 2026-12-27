#!/usr/bin/env bash
# Replay the measured sessions locally. No engine or graph required.
set -euo pipefail
cd "$(dirname "$0")"
tmp="$(mktemp -d)"
trap 'rm -f "$tmp/report.md" "$tmp/sensitivity.tsv"; rmdir "$tmp"' EXIT

python3 -IB -W error replay.py sessions.jsonl \
  --sessions-sha256 72521f062b75dd1d30b5cf855d426483af6c74d584cab86296949abcde5a7418 \
  --report-sha256 0c04759da5b20f256e8135825f5da84714034eae307101df6b0dfef9ca01e9bd \
  --markdown "$tmp/report.md"
cmp report.md "$tmp/report.md"
python3 -IB -W error sensitivity.py sessions.jsonl > "$tmp/sensitivity.tsv"
cmp sensitivity.tsv "$tmp/sensitivity.tsv"
python3 -IB -W error throughput.py
for suite in test_replay.py test_sensitivity.py test_throughput.py; do
  python3 -IB -W error "$suite" -q
done
