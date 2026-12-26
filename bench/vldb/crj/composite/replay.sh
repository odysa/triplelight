#!/bin/sh
# Rebuild both logical-cost curves from a locked release capture.
set -eu
check=bench/vldb/crj/composite
evidence=bench/results/crj-composite-release-01
temp=$(mktemp -d)
trap 'rm -f "$temp/summary.json" "$temp/checkpoints.json"; rmdir "$temp"' EXIT
python3 -IB -W error "$check/run.py" --test
python3 -IB -W error "$check/release_gate.py" verify "$evidence/bundle" \
  --revision f783b96cc222797b3076aea66e01b77586b4b284 \
  --build-pin 17d3e91b1cad49af2fafb184eea3fee9034231ca62352ca42f21fa308e164025 \
  --receipt-pin 9853e9e185f343042c62d8fc99528b81188eb2ef1b912c6e58539edcb637bf8b > "$temp/summary.json"
cmp "$temp/summary.json" "$evidence/summary.json"
python3 -IB -W error "$check/checkpoints.py" > "$temp/checkpoints.json"
cmp "$temp/checkpoints.json" "$evidence/checkpoints.json"
python3 -B -W error -m unittest bench.vldb.crj.partial_hub.test_partial
