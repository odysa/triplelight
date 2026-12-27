#!/usr/bin/env bash
# No engine, source queries or private graph required.
set -euo pipefail
B=$(cd "$(dirname "$0")" && pwd)
R=${1:-$(cd "$B/../../.." && pwd)}
pin=799976c7848178173d8e31ad53779499723186735d036c7e604e8ccb90923008
index=b453ac7812612bee7b51547bc7b2769cf01091e9bf4ab9fad23368b3ebd902e4
python3 -IB "$B/test_replay.py" "$R" -q
python3 -IB "$B/test_index_link.py" "$R" -q
python3 -IB "$B/replay.py" --repo "$R" check "$B/evidence" --pin "$pin" --tables | cmp - "$B/tables.md"
python3 -IB "$B/index_link.py" "$B/evidence" --repo "$R" \
    --pin "$pin" --index-sha256 "$index" --witness "$B/link.json"
python3 -IB "$B/render.py"
