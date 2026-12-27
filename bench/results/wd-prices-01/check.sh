#!/usr/bin/env bash
# Rebuild the checked-in evidence and run synthetic boundary checks.
set -euo pipefail
cd "$(dirname "$0")"
python3 -IB -W error test_replay.py -q
python3 -IB -W error replay.py
python3 -IB -W error price_plot.py
python3 -IB -W error fence.py | python3 -IB -c '
import hashlib, sys
expected = "4359a91c7352ba8fab36401e818640cb0c0ea4d6faa2b8f8dbafc20f8f6ffb9d"
if hashlib.sha256(sys.stdin.buffer.read()).hexdigest() != expected:
    sys.exit("post hoc order sensitivity changed")'
python3 -IB -W error fence.py --positions | diff -u positions.tsv -
