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

matrix=bench/results/crj-deferred-01
python3 -IB -W error "$check/release_gate.py" verify --deferred "$matrix/bundle" \
  --revision 69c710e8a34e2ec705f1295d01d3acd21f1c2b85 \
  --build-pin 1ce04a85a1e8006c01af9d8fa3450eb70e550f0e09cd8658853c502b162a9f57 \
  --receipt-pin 9bbc4e70e564793076d76947e23296d4150dd730978c87dc4647d30687a4bce0 > "$temp/summary.json"
cmp "$temp/summary.json" "$matrix/summary.json"
python3 -IB -c 'import hashlib, pathlib, sys
if hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest() != sys.argv[2]:
    sys.exit("build identity mismatch")' "$matrix/build.json" \
  1ce04a85a1e8006c01af9d8fa3450eb70e550f0e09cd8658853c502b162a9f57
