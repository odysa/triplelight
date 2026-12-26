#!/usr/bin/env bash
# W1 and W4 stay separate even though both contain the P control.
set -euo pipefail
cd "$(dirname "$0")/../../.."
w=bench/vldb/wdbench
d=bench/results/wd-linux-expanded-01
t="$w/w4_tables"
export PYTHONPATH="$PWD:$PWD/$w:$PWD/bench/vldb"
gate=fbb003f49fe6b1fe718067535b958444f8d8bf1a6906fc0f8f70ea1cf30af4bc
full=2b2d424935a607008f7fc2326065ab51841d16f385f1e0c6059b7b3a779cd004
python3 -B -W error "$w/test_w4_public.py"
python3 -B "$w/w4_stage.py" check "$d/gate" --suite gate --sha256 "$gate"
python3 -B "$w/w4_stage.py" check "$d/full" --suite full --sha256 "$full"
python3 -IB -W error "$t/test_report.py" "$d/gate"
python3 -IB -W error "$t/test_comparison.py"
python3 -IB "$t/report.py" "$d/full" --suite full --sha256 "$full" --check "$d/review"
python3 -IB "$t/comparison.py" bench/results/wd-linux-full-01 "$d/full" --w4-pin "$full" --check "$d/history"
