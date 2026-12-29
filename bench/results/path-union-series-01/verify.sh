#!/usr/bin/env bash
# Run only offline readers and their tests, from disposable copies.
set -euo pipefail
python=${PYTHON:-python3}
if [[ $# != 0 && ( $# != 2 || $1 != --history ) ]]; then
    echo 'usage: PYTHON=python3.12 bash verify.sh [--history FULL_CLONE]' >&2
    exit 2
fi
if [[ $# == 2 ]]; then
    set -- --history "$(cd "$2" && pwd -P)"
fi
python=$(command -v "$python")
check() { "$python" -IBS -Werror "$@"; }
scratch=$(mktemp -d "${TMPDIR:-/tmp}/positive-return.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
scratch=$(cd "$scratch" && pwd -P)
export TMPDIR="$scratch"
check "$(dirname "$0")/series.py" --stage "$scratch"
cd "$scratch"
check source/verify.py --final final --bind original=series/original \
    --bind adaptive=series/adaptive --bind span=series/span --bind route=series/route "$@"
cd series
(
    cd original
    check strictkit/tests.py
    check test_replay.py
    check verify.py
)
(
    cd jena
    check tests.py
    check replay.py | cmp - summary.json
)
for study in adaptive span route; do
    (
        cd "$study"
        if [[ $study == route ]]; then
            check evidence/synthetic/tests.py
        else
            check evidence/synthetic01/tests.py
        fi
        check evidence/independent/tests.py
        check test_replay.py
        check verify.py --full
    )
done
check series.py --audit
