#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python=${PYTHON:-python3}
"$python" -IB -W error test_replay.py
"$python" -IB -W error startup/test_replay.py
"$python" -IB -W error replay.py owned --pin 7612e2d829ff49714cb041281451ee78e7aa81530548c85675c6f6e2a8576fa0
"$python" -IB -W error replay.py http --pin 7035fd1b0ec6fc52f92f0bf02cf897978714a215c4efbea88aaacce9af619d52
"$python" -IB -W error startup/replay.py --paired owned --pin 8b5ecd3b5ee73df077be93875eab1174a54fe9d52059bb62778022e536b3d338
"$python" -IB -W error figures/explore.py Owned owned figures/explore-owned.svg
"$python" -IB -W error figures/explore.py HTTP http figures/explore-http.svg
"$python" -IB -W error test_horizons.py
"$python" -IB -W error horizon_chart.py
