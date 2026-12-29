#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python=${PYTHON:-python3}
"$python" -IBS -Werror raw/attempts.py
"$python" -IBS -Werror raw/inspect_slots.py | cmp - raw/slots.json
"$python" -IBS -Werror proof/verify.py
"$python" -IBS -Werror small/verify.py --pins --check
(cd sample
  "$python" -IBS -Werror verify.py --evidence ../../crj-price-game-01/evidence.jsonl --slots ../raw/slots.json
  "$python" -IBS -Werror test_sample.py
)
"$python" -IBS -Werror audit/audit.py . .. | cmp - audit/report.json
(cd fair
  "$python" -IBS -Werror verify.py | cmp - report.json
  "$python" -IBS -Werror check.py | cmp - verify.txt
)
(cd meeting
  "$python" -IBS -Werror verify.py .. ../../crj-price-game-01 | cmp - report.json
  "$python" -IBS -Werror audit.py ../../crj-price-game-01 ../raw ../sample | cmp - verified.txt
)
