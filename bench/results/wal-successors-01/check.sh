#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python=${PYTHON:-python3}
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
for packet in . fixture operator grouped confirmation; do
  (
    cd "$packet"
    if command -v sha256sum >/dev/null 2>&1; then
      sha256sum -c SHA256SUMS
    else
      shasum -a 256 -c SHA256SUMS
    fi
  )
done
for query in ordered set bag full; do
  cmp "fixture/$query.rq" "grouped/$query.rq"
done
"$python" -IBS -Werror fixture/verify.py prepare "$scratch/inputs"
"$python" -IBS -Werror fixture/verify.py inputs "$scratch/inputs"
"$python" -IBS -Werror fixture/verify.py expected "$scratch/answers"
"$python" -IBS -Werror fixture/verify.py check "$scratch/answers" --single
"$python" -IBS -Werror repeat.py --help >/dev/null
(cd operator && "$python" -IBS -Werror replay.py --self-test)
(cd grouped && "$python" -IBS -Werror replay.py && "$python" -IBS -Werror test_replay.py)
(cd confirmation && "$python" -IBS -Werror confirm.py && "$python" -IBS -Werror test_confirm.py)
